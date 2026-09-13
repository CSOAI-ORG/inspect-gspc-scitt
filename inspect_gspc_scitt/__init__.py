# SPDX-License-Identifier: MIT
"""Inspect GSPC scorer + SCITT Transparency Service integration.

Automatically registers every GSPC measurement receipt as a SCITT
Signed Statement (RFC 9943 / COSE_Sign1) and attaches the SCITT
receipt for offline verification.

Usage::

    from inspect_gspc_scitt import gspc_scitt_scorer

    @task
    def my_eval():
        return Task(
            dataset=[...],
            solver=generate(),
            scorer=gspc_scitt_scorer(
                signing_key_path="keys/card-attestation-1.pem",
                ts_url="https://councilof.ai/scitt/v1",
            ),
        )
"""

from .scitt_scorer import gspc_scitt_scorer
from .bridge import receipt_to_scitt_statement, register_and_receipt

__all__ = [
    "gspc_scitt_scorer",
    "receipt_to_scitt_statement",
    "register_and_receipt",
]
