# `bridge` — programmatic access

For when you don't want to use Inspect — directly bridge a receipt into a SCITT statement.

## `receipt_to_scitt_statement()`

```python
from inspect_gspc_scitt.bridge import receipt_to_scitt_statement

statement: bytes = receipt_to_scitt_statement(
    receipt_dict: dict,
    *,
    private_key_pem: bytes | str,
    issuer: str = "did:web:csoai.org#card-attestation-1",
)
```

Wraps a GSPC receipt (as a dict) as a SCITT COSE_Sign1 Signed Statement.

**Parameters:**

| Name | Type | Default | Description |
|------|------|---------|-------------|
| `receipt_dict` | `dict` | (required) | The GSPC receipt as a dict (e.g., from `json.loads()`) |
| `private_key_pem` | `bytes` or `str` | (required) | Ed25519 private key |
| `issuer` | `str` | `did:web:...` | CWT issuer |

**Returns:** `bytes` — CBOR tag 18 COSE_Sign1.

## `register_and_receipt()`

```python
from inspect_gspc_scitt.bridge import register_and_receipt

result: dict = register_and_receipt(
    statement: bytes,
    *,
    ts_url: str | None = None,
    ts_service: Any | None = None,
)
```

Registers a Signed Statement with a TS and returns the receipt.

**Returns:** dict with:

| Key | Type | Description |
|-----|------|-------------|
| `receipt_bytes` | `bytes` | The COSE_Sign1 receipt |
| `entry_id` | `int` | Log position |
| `tree_size` | `int` | New tree size |
| `merkle_root_hex` | `str` | New Merkle root |
| `leaf_hash_hex` | `str` | Leaf hash |
| `mode` | `str` | `"local"` / `"remote"` / `"none"` |

## Use case: convert existing receipts

If you already have a backlog of GSPC receipts (as JSON files), you can retroactively wrap them as SCITT:

```python
import json
from pathlib import Path
from inspect_gspc_scitt import receipt_to_scitt_statement, register_and_receipt
from csoai_scitt_ts import TransparencyService

ts = TransparencyService(db_path="scitt.db", log_private_key_pem=ts_key)
key_pem = open("keys/card.pem", "rb").read()

for receipt_path in sorted(Path("old_receipts/").glob("*.json")):
    receipt_dict = json.loads(receipt_path.read_text())
    
    statement = receipt_to_scitt_statement(
        receipt_dict,
        private_key_pem=key_pem,
    )
    
    result = register_and_receipt(statement, ts_service=ts)
    print(f"Registered {receipt_path.name}: entry {result['entry_id']}")
    
    # Save the SCITT receipt
    scitt_receipt_path = receipt_path.with_suffix(".scitt.cose")
    scitt_receipt_path.write_bytes(result["receipt_bytes"])
```

## Use case: batch attestation

Register a batch of measurement cards as SCITT attestations:

```python
import hashlib
from inspect_gspc_scitt import receipt_to_scitt_statement, register_and_receipt
from csoai_scitt_ts import TransparencyService

ts = TransparencyService(db_path="scitt.db", log_private_key_pem=ts_key)

def attest_card(card, key_pem):
    """Sign and register a single card as SCITT."""
    statement = receipt_to_scitt_statement(card, private_key_pem=key_pem)
    return register_and_receipt(statement, ts_service=ts)

# Batch process
cards = load_cards_from_db()
results = [attest_card(c, key_pem) for c in cards]
print(f"Registered {len(results)} cards, tree size {ts.tree_size}")
```

## Use case: HTTP-only mode

If you only have HTTP access to a remote TS:

```python
from inspect_gspc_scitt.bridge import register_and_receipt

result = register_and_receipt(
    statement,
    ts_url="https://councilof.ai/scitt/v1",
)
print(f"Entry {result['entry_id']} registered remotely")
```

The function transparently handles HTTP (using `urllib`, no extra deps).

## When to use the bridge vs the scorer

| Use the scorer when | Use the bridge when |
|--------------------|---------------------|
| You're running an Inspect eval | You're integrating with a different framework |
| You want automatic metrics | You want manual control over registration |
| You're new to SCITT | You're retrofitting existing receipts |

The scorer is essentially: `_score_all_axes + sign_receipt + receipt_to_scitt_statement + register_and_receipt + build_metadata`.

## See also

- [Scorer API](scorer.md) — the high-level Inspect integration
- [Metadata](metadata.md) — what gets attached to scores
