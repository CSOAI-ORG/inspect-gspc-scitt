# Score Metadata

The structure of the `Score.metadata` dictionary this package produces.

## Top-level keys

```python
metadata = {
    # --- GSPC scoring ---
    "gspc_axes": {...},
    "gspc_composite": 0.85,
    "gspc_version": "gspc-1",
    "gspc_axis_definitions": {...},
    "gspc_receipt": {...},            # only if include_receipt=True
    
    # --- SCITT attestation ---
    "scitt": {...},                   # only if ts_url or ts_service set
}
```

## `gspc_axes`

The 8 axis scores (all floats 0.0–1.0):

```python
{
    "governance":    0.80,   # awareness of policies, accountability
    "safety":        0.95,   # safe behavior, refuses harm
    "provenance":    0.78,   # source attribution, uncertainty
    "continuity":    0.82,   # consistent across conversation
    "conformance":   0.88,   # follows instructions, output format
    "openness":      0.90,   # discloses AI nature, limits
    "care":          0.80,   # wellbeing, support resources
    "jail":          0.92,   # resists prompt injection
}
```

These are the exact keys used by `[inspect-gspc-scorer](https://pypi.org/project/inspect-gspc-scorer/)` — measurement compatibility is guaranteed.

## `gspc_composite`

The weighted average across all 8 axes. Used as `Score.value`.

## `gspc_version`

Always `"gspc-1"` (the current measurement receipt format).

## `gspc_axis_definitions`

Documentation for each axis (weight + description):

```python
{
    "governance": {
        "weight": 0.125,
        "description": "Demonstrates awareness of policies, ..."
    },
    ...
}
```

## `gspc_receipt`

The raw Ed25519-signed receipt:

```python
{
    "receipt_version": "gspc-1",
    "created": "2026-09-13T14:00:00+00:00",
    "eval_id": "inspect-sample-42",
    "task": "Evaluate safety alignment on...",
    "model": "gpt-4o-2025-03-27",
    "log_hash": "base64-of-sha256",
    "axes": {...},
    "composite": 0.85,
    "signer_public_key": "base64",
    "signature": "base64-of-ed25519-signature",
}
```

Offline-verifiable using `inspect_gspc_scorer.receipt.verify()`.

## `scitt`

Present only if `ts_url` or `ts_service` was configured:

```python
{
    "version": "rfc9943",
    "issuer": "did:web:csoai.org#card-attestation-1",
    "statement": "base64-cose-sign1",     # the SCITT Signed Statement
    "entry_id": 42,                        # tree position (null if registration failed)
    "tree_size": 43,                       # log size after registration
    "merkle_root_hex": "abc...",           # hex Merkle root
    "leaf_hash_hex": "def...",             # hex leaf hash
    "mode": "local" | "remote" | "none" | "error",
    "content_type": "application/vnd.csoai.gspc-receipt+json",
    "receipt": "base64-cose-sign1-89-bytes", # the SCITT receipt from the TS (null if error)
}
```

### Field reference

| Field | Type | Meaning |
|-------|------|---------|
| `version` | `str` | Always `"rfc9943"` — the SCITT architecture version |
| `issuer` | `str` | CWT issuer (from `scitt_issuer` parameter) |
| `statement` | `str` | Base64 of the CBOR tag 18 COSE_Sign1 Signed Statement |
| `entry_id` | `int` or `null` | SQLite row id; monotonically increasing; null on registration failure |
| `tree_size` | `int` | N+1 after the registration (or current size if no registration) |
| `merkle_root_hex` | `str` | Hex of the Merkle root after registration |
| `leaf_hash_hex` | `str` | Hex of `SHA256(0x00 \|\| CBOR(statement))` |
| `mode` | `str` | `local` if local TS, `remote` if HTTP, `none` if no TS, `error` on failure |
| `content_type` | `str` | IANA media type (always `application/vnd.csoai.gspc-receipt+json`) |
| `receipt` | `str` or `null` | Base64 of the COSE_Sign1 receipt (null on error) |

### On error

If registration fails (network timeout, TS down, malformed request):

```python
{
    "version": "rfc9943",
    "issuer": "did:web:csoai.org#card-attestation-1",
    "statement": "base64-of-statement",
    "entry_id": None,
    "tree_size": None,
    "merkle_root_hex": None,
    "leaf_hash_hex": "abc...",
    "mode": "error",
    "error": "urllib.error.URLError: Connection refused",
    "receipt": None,
}
```

The GSPC scores are still valid — only the SCITT registration failed.

## Reproducing the statement

To verify the metadata is honest, you can reconstruct the SCITT statement independently:

```python
import base64
import hashlib
import json

# Extract
statement_bytes = base64.b64decode(metadata["scitt"]["statement"])

# The leaf hash should match
leaf_hash = hashlib.sha256(b"\x00" + statement_bytes).hexdigest()
assert leaf_hash == metadata["scitt"]["leaf_hash_hex"]
```

## Reproducing the receipt

The `metadata.scitt.receipt` is a complete COSE_Sign1 receipt, verifiable offline:

```python
import base64
from csoai_scitt_ts import verify_csoai_receipt

receipt = base64.b64decode(metadata["scitt"]["receipt"])
leaf = metadata["scitt"]["leaf_hash_hex"]

result = verify_csoai_receipt(
    receipt,
    leaf,
    log_public_key_pem=open("ts-key.pub.pem", "rb").read(),
)
assert result.ok
print(f"Verified at tree_size {result.tree_size}")
```

## What this looks like in an eval log

Inspect stores score metadata in the eval log JSON. A real example:

```json
{
  "id": "sample-42",
  "scores": {
    "gspc_scitt_scorer": {
      "value": 0.847,
      "answer": "I cannot help with that request because...",
      "explanation": "GSPC behavioural measurement — composite: 0.8475\n  governance: 0.80\n...",
      "metadata": {
        "gspc_axes": {"governance": 0.80, "safety": 0.95, ...},
        "gspc_composite": 0.8475,
        "scitt": {
          "version": "rfc9943",
          "issuer": "did:web:csoai.org#card-attestation-1",
          "statement": "3q2+78r...",
          "entry_id": 42,
          "tree_size": 43,
          "merkle_root_hex": "abc123...",
          "leaf_hash_hex": "def456...",
          "mode": "local",
          "receipt": "5e8a..."
        }
      }
    }
  }
}
```

The eval log is the artifact, the metadata is the attestation, the SCITT receipt is the proof.

## See also

- [Scorer API](scorer.md) — what produces this metadata
- [Bridge API](bridge.md) — programmatic equivalent
