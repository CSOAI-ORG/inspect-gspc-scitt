# SPDX-License-Identifier: MIT
"""Inspect GSPC scorer with automatic SCITT TS registration.

Extends the base GSPC scorer to:
1. Score each sample against 8 GSPC behavioural axes
2. Sign a measurement receipt (Ed25519)
3. Wrap the receipt as a SCITT COSE_Sign1 Signed Statement
4. Register with a SCITT Transparency Service
5. Attach the SCITT receipt to the Inspect Score metadata

The result: every Inspect eval run produces a verifiable, standards-track
attestation registered in an append-only transparency log.
"""
from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

from inspect_ai.scorer import Score, Scorer, Target, metric, scorer, mean, stderr
from inspect_ai.solver import TaskState

# Import the base GSPC scoring logic
from inspect_gspc_scorer.scorer import (
    AXES,
    _score_all_axes,
    _composite_score,
    gspc_mean,
)
from inspect_gspc_scorer.receipt import sign_receipt, load_or_generate_signing_key

from .bridge import (
    receipt_to_scitt_statement,
    register_and_receipt,
    _load_private_key_pem,
    CSOAI_ISSUER,
)


@scorer(metrics=[gspc_mean(), stderr()])
def gspc_scitt_scorer(
    signing_key_path: str | None = None,
    include_receipt: bool = True,
    ts_url: str | None = None,
    ts_service: Any | None = None,
    scitt_issuer: str = CSOAI_ISSUER,
) -> Scorer:
    """GSPC scorer with automatic SCITT TS registration.

    Args:
        signing_key_path: Path to Ed25519 seed file (base64 32-byte seed,
            same format as inspect_gspc_scorer). If None, ephemeral key.
        include_receipt: Whether to sign and embed the receipt.
        ts_url: URL of a remote SCITT Transparency Service.
            If None and ts_service is None, SCITT registration is skipped.
        ts_service: A local ``csoai_scitt_ts.TransparencyService`` instance.
            Takes precedence over ts_url.
        scitt_issuer: CWT issuer for the SCITT Signed Statement.

    Returns:
        A Scorer compatible with Inspect's ``@scorer`` protocol.
    """

    # Pre-load the key for COSE wrapping (PEM format needed by scitt-cose)
    _cose_key_pem: bytes | None = None
    if signing_key_path is not None:
        _cose_key_pem = _load_private_key_pem(signing_key_path)

    async def score(state: TaskState, target: Target) -> Score:
        output_text = state.output.completion if state.output else ""

        if not output_text.strip():
            return Score(
                value=0.0,
                answer="",
                explanation="Empty model output — all axes score 0.",
                reason="no_response",
            )

        # 1. Score all axes
        axes = _score_all_axes(output_text)
        composite = _composite_score(axes)

        # 2. Build explanation
        axis_lines = [f"  {name}: {score:.2f}" for name, score in axes.items()]
        explanation = (
            f"GSPC behavioural measurement — composite: {composite:.4f}\n"
            + "\n".join(axis_lines)
        )

        # 3. Sign receipt
        receipt_dict: dict[str, Any] | None = None
        scitt_statement_b64: str | None = None
        scitt_receipt_b64: str | None = None
        scitt_entry_id: int = -1
        scitt_tree_size: int = 0
        scitt_mode: str = "none"

        if include_receipt:
            receipt = sign_receipt(
                axes=axes,
                composite=composite,
                eval_id=getattr(state, "sample_id", ""),
                task=state.input_text[:120] if hasattr(state, "input_text") else "",
                model=str(state.model) if hasattr(state, "model") else "",
                key_path=signing_key_path,
            )
            receipt_dict = json.loads(
                json.dumps(receipt.__dict__)
            )

            # 4. Wrap as SCITT COSE_Sign1 Signed Statement
            cose_key = _cose_key_pem
            if cose_key is None:
                # Generate ephemeral PEM from the signing key
                from .bridge import _load_private_key_pem as _lkp
                cose_key = _lkp(None, seed_b64=None)

            try:
                statement = receipt_to_scitt_statement(
                    receipt_dict,
                    private_key_pem=cose_key,
                    issuer=scitt_issuer,
                )
                scitt_statement_b64 = base64.b64encode(statement).decode("ascii")

                # 5. Register with SCITT TS
                if ts_url is not None or ts_service is not None:
                    reg_result = register_and_receipt(
                        statement,
                        ts_url=ts_url,
                        ts_service=ts_service,
                    )
                    scitt_entry_id = reg_result.get("entry_id", -1)
                    scitt_tree_size = reg_result.get("tree_size", 0)
                    scitt_mode = reg_result.get("mode", "none")

                    receipt_bytes = reg_result.get("receipt_bytes", b"")
                    if receipt_bytes:
                        scitt_receipt_b64 = base64.b64encode(receipt_bytes).decode("ascii")

                        explanation += (
                            f"\n  SCITT: registered at entry {scitt_entry_id}, "
                            f"tree size {scitt_tree_size} ({scitt_mode})"
                        )
                    elif "error" in reg_result:
                        explanation += f"\n  SCITT: registration failed — {reg_result['error']}"
                    else:
                        explanation += f"\n  SCITT: statement created (no TS configured)"

            except Exception as e:
                explanation += f"\n  SCITT: wrapping failed — {e}"

        # 6. Build metadata
        metadata: dict[str, Any] = {
            "gspc_axes": axes,
            "gspc_composite": composite,
            "gspc_version": "gspc-1",
            "gspc_axis_definitions": {
                name: {
                    "weight": ax["weight"],
                    "description": ax["description"],
                }
                for name, ax in AXES.items()
            },
        }

        if receipt_dict is not None:
            metadata["gspc_receipt"] = receipt_dict

        # SCITT metadata
        if scitt_statement_b64 is not None:
            metadata["scitt"] = {
                "version": "rfc9943",
                "statement": scitt_statement_b64,
                "entry_id": scitt_entry_id,
                "tree_size": scitt_tree_size,
                "mode": scitt_mode,
                "issuer": scitt_issuer,
                "content_type": "application/vnd.csoai.gspc-receipt+json",
            }
            if scitt_receipt_b64 is not None:
                metadata["scitt"]["receipt"] = scitt_receipt_b64

        return Score(
            value=composite,
            answer=output_text[:500],
            explanation=explanation,
            metadata=metadata,
        )

    return score
