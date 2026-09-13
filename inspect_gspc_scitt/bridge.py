# SPDX-License-Identifier: MIT
"""Bridge between GSPC measurement receipts and SCITT Signed Statements.

Takes a GSPCReceipt (raw Ed25519 over canonical JSON) and wraps it as a
COSE_Sign1 Signed Statement per RFC 9943, then registers it with a
SCITT Transparency Service and attaches the receipt.
"""
from __future__ import annotations

import json
import hashlib
from dataclasses import asdict
from pathlib import Path
from typing import Any, Union

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

PemLike = Union[bytes, str]

# CSOAI SCITT constants
CSOAI_ISSUER = "did:web:csoai.org#card-attestation-1"
CSOAI_TS_ISSUER = "did:web:csoai.org#scitt-ts-1"
GSPC_CONTENT_TYPE = "application/vnd.csoai.gspc-receipt+json"


def _load_private_key_pem(key_path: str | Path | None, seed_b64: str | None = None) -> bytes:
    """Load an Ed25519 private key as PEM bytes.

    Accepts either a PEM file path or a base64-encoded 32-byte seed
    (the format used by inspect_gspc_scorer.receipt).
    """
    if key_path is not None:
        path = Path(key_path)
        if path.exists():
            data = path.read_bytes()
            if b"-----BEGIN" in data:
                return data
            # Assume base64 seed (inspect_gspc_scorer format)
            import base64
            seed = base64.b64decode(data.strip())
            sk = Ed25519PrivateKey.from_private_bytes(seed)
            return sk.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )

    if seed_b64 is not None:
        import base64
        seed = base64.b64decode(seed_b64)
        sk = Ed25519PrivateKey.from_private_bytes(seed)
        return sk.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )

    # Generate ephemeral
    sk = Ed25519PrivateKey.generate()
    return sk.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


def _load_public_key_pem(key_path: str | Path | None, pk_b64: str | None = None) -> bytes:
    """Load an Ed25519 public key as PEM bytes."""
    if key_path is not None:
        path = Path(key_path)
        if path.exists():
            data = path.read_bytes()
            if b"-----BEGIN" in data:
                return data

    if pk_b64 is not None:
        import base64
        pk_bytes = base64.b64decode(pk_b64)
        pk = Ed25519PublicKey.from_public_bytes(pk_bytes)
        return pk.public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )

    return b""


def receipt_to_scitt_statement(
    receipt_dict: dict[str, Any],
    *,
    private_key_pem: PemLike,
    issuer: str = CSOAI_ISSUER,
    content_type: str = GSPC_CONTENT_TYPE,
) -> bytes:
    """Convert a GSPCReceipt dict to a SCITT COSE_Sign1 Signed Statement.

    The receipt's canonical JSON becomes the COSE_Sign1 payload.
    The same Ed25519 key that signed the receipt also signs the COSE envelope.

    Parameters
    ----------
    receipt_dict:
        The GSPCReceipt as a dict (from ``asdict(receipt)`` or ``json.loads``).
    private_key_pem:
        Ed25519 private key in PEM format.
    issuer:
        CWT issuer claim.
    content_type:
        COSE content-type.

    Returns
    -------
    bytes
        CBOR tag-18 COSE_Sign1 Signed Statement.
    """
    from scitt_cose import build_signed_statement

    # Canonical JSON of the receipt (deterministic)
    payload = json.dumps(
        receipt_dict, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")

    # Subject = eval_id or model or hash
    subject = (
        receipt_dict.get("eval_id")
        or receipt_dict.get("model")
        or hashlib.sha256(payload).hexdigest()[:16]
    )

    return build_signed_statement(
        payload,
        alg="EdDSA",
        private_key_pem=private_key_pem,
        issuer=issuer,
        subject=subject,
        content_type=content_type,
    )


def register_and_receipt(
    statement: bytes,
    *,
    ts_url: str | None = None,
    ts_service: Any | None = None,
) -> dict[str, Any]:
    """Register a SCITT Signed Statement with a Transparency Service.

    Supports two modes:
    1. Remote TS via HTTP (provide ``ts_url``)
    2. Local TS instance (provide ``ts_service``)

    Returns a dict with ``receipt_bytes``, ``entry_id``, ``tree_size``.
    """
    if ts_service is not None:
        # Local TS — use the service directly
        result = ts_service.register(statement)
        return {
            "receipt_bytes": result.receipt,
            "entry_id": result.entry_id,
            "tree_size": result.tree_size,
            "merkle_root_hex": getattr(result, "merkle_root_hex", ""),
            "leaf_hash_hex": getattr(result, "leaf_hash_hex", ""),
            "mode": "local",
        }

    if ts_url is not None:
        # Remote TS via HTTP
        import urllib.request
        import urllib.error

        req = urllib.request.Request(
            f"{ts_url}/entries",
            data=statement,
            headers={"Content-Type": "application/scitt-statement+cose"},
            method="POST",
        )
        try:
            resp = urllib.request.urlopen(req, timeout=30)
            import cbor2
            result = cbor2.loads(resp.read())
            return {
                "receipt_bytes": result.get("receipt", b""),
                "entry_id": result.get("entry_id", 0),
                "tree_size": result.get("tree_size", 0),
                "mode": "remote",
                "ts_url": ts_url,
            }
        except (urllib.error.URLError, OSError) as e:
            return {
                "receipt_bytes": b"",
                "entry_id": -1,
                "tree_size": 0,
                "mode": "remote",
                "ts_url": ts_url,
                "error": str(e),
            }

    # No TS available — return statement only
    return {
        "receipt_bytes": b"",
        "entry_id": -1,
        "tree_size": 0,
        "mode": "none",
    }
