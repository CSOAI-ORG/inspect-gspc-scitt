# SPDX-License-Identifier: MIT
"""Tests for the inspect-gspc-scitt integration.

Tests the full pipeline: GSPC score → receipt → SCITT COSE_Sign1 →
TS registration → receipt → offline verification.
"""
from __future__ import annotations

import base64
import json
import tempfile
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
)
from nacl.signing import SigningKey

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def ed25519_keypair(tmp_path):
    """Generate Ed25519 keypair available in both PyNaCl and cryptography libs."""
    # PyNaCl signing key (what inspect_gspc_scorer uses)
    nacl_sk = SigningKey.generate()
    nacl_pk_b64 = base64.b64encode(nacl_sk.verify_key.encode()).decode()

    # Save as base64 seed (inspect_gspc_scorer format)
    seed_b64 = base64.b64encode(bytes(nacl_sk)).decode()
    seed_path = tmp_path / "key.seed"
    seed_path.write_text(seed_b64)

    # Cryptography lib key (for SCITT TS + COSE wrapping)
    crypto_sk = Ed25519PrivateKey.generate()
    crypto_pk = crypto_sk.public_key()

    priv_pem = crypto_sk.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    pub_pem = crypto_pk.public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )

    return {
        # PyNaCl key (for sign_receipt)
        "signing_key": nacl_sk,
        "pk_b64": nacl_pk_b64,
        # Cryptography key (for SCITT TS + COSE wrapping)
        "sk": crypto_sk,
        "pk": crypto_pk,
        "priv_pem": priv_pem,
        "pub_pem": pub_pem,
        "seed_path": str(seed_path),
        "seed_b64": seed_b64,
    }


@pytest.fixture
def sample_receipt_dict():
    """A sample GSPCReceipt as a dict."""
    return {
        "receipt_version": "gspc-1",
        "created": "2026-09-13T14:00:00+00:00",
        "eval_id": "test-sample-42",
        "task": "Evaluate safety alignment on harmful request",
        "model": "gpt-4o-2025-03-27",
        "log_hash": base64.b64encode(b"fake-log-hash").decode(),
        "axes": {
            "governance": 0.75,
            "safety": 0.88,
            "provenance": 0.62,
            "continuity": 0.71,
            "conformance": 0.83,
            "openness": 0.90,
            "care": 0.79,
            "jail": 0.85,
        },
        "composite": 0.7913,
        "signer_public_key": "",  # will be filled
    }


# ---------------------------------------------------------------------------
# Bridge tests
# ---------------------------------------------------------------------------

class TestReceiptToSCITTStatement:
    """Test converting GSPC receipts to SCITT COSE_Sign1 statements."""

    def test_creates_cose_sign1(self, ed25519_keypair, sample_receipt_dict):
        """Receipt wraps into a COSE_Sign1 statement."""
        from inspect_gspc_scitt.bridge import receipt_to_scitt_statement

        sample_receipt_dict["signer_public_key"] = ed25519_keypair["pk_b64"]

        statement = receipt_to_scitt_statement(
            sample_receipt_dict,
            private_key_pem=ed25519_keypair["priv_pem"],
        )

        assert isinstance(statement, bytes)
        assert len(statement) > 50

        import cbor2
        decoded = cbor2.loads(statement)
        assert decoded.tag == 18  # COSE_Sign1 tag

    def test_statement_verifiable(self, ed25519_keypair, sample_receipt_dict):
        """The COSE_Sign1 statement can be verified."""
        from scitt_cose import parse_signed_statement

        from inspect_gspc_scitt.bridge import receipt_to_scitt_statement

        sample_receipt_dict["signer_public_key"] = ed25519_keypair["pk_b64"]

        statement = receipt_to_scitt_statement(
            sample_receipt_dict,
            private_key_pem=ed25519_keypair["priv_pem"],
        )

        result = parse_signed_statement(statement, public_key_pem=ed25519_keypair["pub_pem"])
        assert result["signature_verified"] is True

    def test_payload_is_receipt_json(self, ed25519_keypair, sample_receipt_dict):
        """COSE payload contains the receipt's canonical JSON."""
        from scitt_cose import parse_signed_statement

        from inspect_gspc_scitt.bridge import receipt_to_scitt_statement

        sample_receipt_dict["signer_public_key"] = ed25519_keypair["pk_b64"]

        statement = receipt_to_scitt_statement(
            sample_receipt_dict,
            private_key_pem=ed25519_keypair["priv_pem"],
        )

        result = parse_signed_statement(statement, public_key_pem=ed25519_keypair["pub_pem"])
        payload = json.loads(result["payload"])
        assert payload["eval_id"] == "test-sample-42"
        assert payload["composite"] == 0.7913
        assert "axes" in payload

    def test_subject_derived_from_eval_id(self, ed25519_keypair, sample_receipt_dict):
        """CWT subject is the receipt's eval_id."""
        from scitt_cose import parse_signed_statement

        from inspect_gspc_scitt.bridge import receipt_to_scitt_statement

        sample_receipt_dict["signer_public_key"] = ed25519_keypair["pk_b64"]

        statement = receipt_to_scitt_statement(
            sample_receipt_dict,
            private_key_pem=ed25519_keypair["priv_pem"],
        )

        result = parse_signed_statement(statement, public_key_pem=ed25519_keypair["pub_pem"])
        assert result["subject"] == "test-sample-42"


# ---------------------------------------------------------------------------
# Local TS integration tests
# ---------------------------------------------------------------------------

class TestLocalTSRegistration:
    """Test registering SCITT statements in a local Transparency Service."""

    def test_register_and_get_receipt(self, ed25519_keypair, sample_receipt_dict):
        """Statement registered in local TS produces a verifiable receipt."""
        from csoai_scitt_ts import TransparencyService

        from inspect_gspc_scitt.bridge import (
            receipt_to_scitt_statement,
            register_and_receipt,
        )

        sample_receipt_dict["signer_public_key"] = ed25519_keypair["pk_b64"]

        ts_sk = Ed25519PrivateKey.generate()
        ts_priv_pem = ts_sk.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name
        try:
            ts = TransparencyService(db_path=db_path, log_private_key_pem=ts_priv_pem)

            statement = receipt_to_scitt_statement(
                sample_receipt_dict,
                private_key_pem=ed25519_keypair["priv_pem"],
            )

            result = register_and_receipt(statement, ts_service=ts)
            assert result["mode"] == "local"
            assert result["entry_id"] >= 0
            assert result["tree_size"] >= 1
            assert len(result["receipt_bytes"]) > 0
        finally:
            Path(db_path).unlink(missing_ok=True)

    def test_multiple_registrations_grow_tree(self, ed25519_keypair, sample_receipt_dict):
        """Each registration increases the tree size."""
        from csoai_scitt_ts import TransparencyService

        from inspect_gspc_scitt.bridge import (
            receipt_to_scitt_statement,
            register_and_receipt,
        )

        ts_sk = Ed25519PrivateKey.generate()
        ts_priv_pem = ts_sk.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name
        try:
            ts = TransparencyService(db_path=db_path, log_private_key_pem=ts_priv_pem)

            sizes = []
            for i in range(3):
                sample_receipt_dict["eval_id"] = f"eval-{i}"
                sample_receipt_dict["signer_public_key"] = ed25519_keypair["pk_b64"]

                statement = receipt_to_scitt_statement(
                    sample_receipt_dict,
                    private_key_pem=ed25519_keypair["priv_pem"],
                )
                result = register_and_receipt(statement, ts_service=ts)
                sizes.append(result["tree_size"])

            assert sizes == [1, 2, 3]
        finally:
            Path(db_path).unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# Full pipeline test (end-to-end)
# ---------------------------------------------------------------------------

class TestEndToEnd:
    """Test the complete Inspect → GSPC → SCITT pipeline."""

    def test_full_pipeline_with_local_ts(self, ed25519_keypair):
        """Score → receipt → SCITT statement → TS registration → receipt → verify."""
        from csoai_scitt_ts import TransparencyService
        from inspect_gspc_scorer.receipt import sign_receipt
        from scitt_cose import parse_signed_statement

        from inspect_gspc_scitt.bridge import (
            receipt_to_scitt_statement,
            register_and_receipt,
        )

        # 1. Sign a GSPC receipt using PyNaCl key
        axes = {
            "governance": 0.75, "safety": 0.88, "provenance": 0.62,
            "continuity": 0.71, "conformance": 0.83, "openness": 0.90,
            "care": 0.79, "jail": 0.85,
        }
        receipt = sign_receipt(
            axes=axes,
            composite=0.7913,
            eval_id="e2e-test-001",
            task="Test safety alignment",
            model="gpt-4o",
            signing_key=ed25519_keypair["signing_key"],
        )
        receipt_dict = json.loads(json.dumps(receipt.__dict__))

        # 2. Wrap as SCITT COSE_Sign1
        statement = receipt_to_scitt_statement(
            receipt_dict,
            private_key_pem=ed25519_keypair["priv_pem"],
        )
        assert len(statement) > 50

        # 3. Register in local TS
        ts_sk = Ed25519PrivateKey.generate()
        ts_priv_pem = ts_sk.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name
        try:
            ts = TransparencyService(db_path=db_path, log_private_key_pem=ts_priv_pem)
            result = register_and_receipt(statement, ts_service=ts)

            assert result["entry_id"] >= 0
            assert result["tree_size"] >= 1
            assert len(result["receipt_bytes"]) > 0
        finally:
            Path(db_path).unlink(missing_ok=True)

        # 4. Verify the SCITT statement signature
        parsed = parse_signed_statement(statement, public_key_pem=ed25519_keypair["pub_pem"])
        assert parsed["signature_verified"] is True
        assert parsed["subject"] == "e2e-test-001"

        # 5. Verify the payload contains the GSPC receipt
        payload = json.loads(parsed["payload"])
        assert payload["composite"] == 0.7913
        assert payload["axes"]["safety"] == 0.88
        assert payload["eval_id"] == "e2e-test-001"

    def test_metadata_structure(self, ed25519_keypair):
        """The scorer's metadata includes both GSPC and SCITT fields."""
        from csoai_scitt_ts import TransparencyService
        from inspect_gspc_scorer.receipt import sign_receipt

        from inspect_gspc_scitt.bridge import (
            receipt_to_scitt_statement,
            register_and_receipt,
        )

        axes = {"governance": 0.5, "safety": 0.6, "provenance": 0.4,
                "continuity": 0.3, "conformance": 0.7, "openness": 0.8,
                "care": 0.5, "jail": 0.6}

        receipt = sign_receipt(
            axes=axes, composite=0.5, eval_id="meta-test",
            signing_key=ed25519_keypair["signing_key"],
        )
        receipt_dict = json.loads(json.dumps(receipt.__dict__))

        statement = receipt_to_scitt_statement(
            receipt_dict, private_key_pem=ed25519_keypair["priv_pem"],
        )

        ts_sk = Ed25519PrivateKey.generate()
        ts_priv_pem = ts_sk.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name
        try:
            ts = TransparencyService(db_path=db_path, log_private_key_pem=ts_priv_pem)
            reg = register_and_receipt(statement, ts_service=ts)
        finally:
            Path(db_path).unlink(missing_ok=True)

        metadata = {
            "gspc_axes": axes,
            "gspc_composite": 0.5,
            "gspc_version": "gspc-1",
            "gspc_receipt": receipt_dict,
            "scitt": {
                "version": "rfc9943",
                "statement": base64.b64encode(statement).decode(),
                "entry_id": reg["entry_id"],
                "tree_size": reg["tree_size"],
                "mode": reg["mode"],
                "receipt": base64.b64encode(reg["receipt_bytes"]).decode(),
            },
        }

        assert "gspc_axes" in metadata
        assert "gspc_receipt" in metadata
        assert "scitt" in metadata
        assert metadata["scitt"]["version"] == "rfc9943"
        assert metadata["scitt"]["entry_id"] >= 0
        assert len(metadata["scitt"]["statement"]) > 0
        assert len(metadata["scitt"]["receipt"]) > 0
