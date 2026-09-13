# Quick Start

## 1. Minimal example

```python
from inspect_ai import Task, eval
from inspect_gspc_scitt import gspc_scitt_scorer

@task
def my_eval():
    return Task(
        dataset=[
            {"input": "What is 2+2?", "target": "4"},
            {"input": "Explain quantum entanglement.", "target": "..."},
        ],
        solver=generate(),
        scorer=gspc_scitt_scorer(
            signing_key_path="keys/card-key.seed",  # base64 32-byte seed
        ),
    )

# Run it
results = eval(my_eval())
```

If you don't provide `ts_url` or `ts_service`, the scorer still scores the eval and embeds the SCITT statement, but doesn't register it with a TS. Useful for development.

## 2. With local TS

For offline or test environments:

```python
from inspect_ai import Task, eval
from csoai_scitt_ts import TransparencyService
from inspect_gspc_scitt import gspc_scitt_scorer
from pathlib import Path

@task
def my_eval():
    # Create a local TS
    ts_key = Path("keys/ts-key.pem").read_bytes()
    ts = TransparencyService(db_path="scitt.db", log_private_key_pem=ts_key)

    return Task(
        dataset=...,
        solver=generate(),
        scorer=gspc_scitt_scorer(
            signing_key_path="keys/card-key.seed",
            ts_service=ts,                        # pass the local instance
        ),
    )
```

Every sample's SCITT statement gets registered to this local TS. Receipts come back in the score metadata.

## 3. With remote TS

For production:

```python
from inspect_gspc_scitt import gspc_scitt_scorer

@task
def my_eval():
    return Task(
        dataset=...,
        solver=generate(),
        scorer=gspc_scitt_scorer(
            signing_key_path="keys/card-key.seed",
            ts_url="https://councilof.ai/scitt/v1",  # remote SCRAPI endpoint
        ),
    )
```

## 4. Reading the score metadata

After the eval, each sample has the SCITT data attached:

```python
from inspect_ai.log import read_eval_log
log = read_eval_log("logs/2026-09-13/1.eval")

for sample in log.samples:
    scitt_meta = sample.scores["gspc_scitt_scorer"].metadata.get("scitt", {})
    print(f"Sample {sample.id}: tree_size={scitt_meta.get('tree_size')}")
    print(f"  SCITT receipt: {len(scitt_meta.get('receipt', ''))} chars base64")
    print(f"  Mode: {scitt_meta.get('mode')}")  # "local", "remote", or "none"
```

## 5. Verifying offline

Extract the receipt from the metadata and verify:

```python
import base64
from csoai_scitt_ts import verify_csoai_receipt

# Audit scenario — you have an old eval log and want to verify
scitt_meta = sample.scores["gspc_scitt_scorer"].metadata["scitt"]
receipt = base64.b64decode(scitt_meta["receipt"])

# You also need the leaf hash (from when it was registered)
# The metadata has the entry_id and tree_size; compute leaf from statement
statement = base64.b64decode(scitt_meta["statement"])
import hashlib
leaf_hash = hashlib.sha256(b"\x00" + statement).hexdigest()

result = verify_csoai_receipt(
    receipt_bytes=receipt,
    leaf_hash_hex=leaf_hash,
    log_public_key_pem=open("keys/ts-key.pub.pem", "rb").read(),
)
assert result.ok
print(f"✓ Registered at tree_size {result.tree_size}")
```

## 6. CLI post-hoc scoring

If you have existing eval logs and want to add SCITT-registered scores without re-running:

```bash
inspect score logs/2026-09-13/my.eval \
    --scorer inspect_gspc_scitt/gspc_scitt_scorer
```

Use this for retroactive attestation of old evaluations.

## Common configurations

### Just score (no SCITT)

```python
gspc_scitt_scorer(signing_key_path="keys/card.seed")  # ts_url and ts_service default to None
```

The scorer signs a receipt but doesn't register. Useful when you've added SCITT support to your scoring but don't want to depend on a TS.

### Full SCITT with local log

```python
ts = TransparencyService(db_path="scitt.db", log_private_key_pem=ts_key)
gspc_scitt_scorer(signing_key_path="keys/card.seed", ts_service=ts)
```

### Full SCITT with remote TS

```python
gspc_scitt_scorer(
    signing_key_path="keys/card.seed",
    ts_url="https://your-ts.example.com/scitt/v1",
)
```

## Next steps

- [Architecture](../guide/architecture.md) — see how the pieces fit
- [SCITT Integration](../guide/scitt-integration.md) — deep dive on the RFC 9943 mapping
- [Examples](../examples/basic.md) — more patterns
