# Basic Usage

The three modes of using `inspect-gspc-scitt` side by side.

## Mode 1: Score-only (fastest, no SCITT)

Best for: development, day-to-day scoring when you don't need attestation yet.

```python
from inspect_ai import Task, eval
from inspect_gspc_scitt import gspc_scitt_scorer

@task
def quick_eval():
    return Task(
        dataset=[{"input": q, "target": a} for q, a in prompts],
        solver=generate(),
        scorer=gspc_scitt_scorer(
            signing_key_path="keys/card-seed.b64",
            # No ts_url, no ts_service → score-only mode
        ),
    )

results = eval(quick_eval())
```

**What you get:**

- GSPC scores per sample
- Ed25519 receipt embedded (still verifiable offline)
- No SCITT metadata
- ~6ms per sample

**Useful when:**

- You're prototyping
- Don't have a TS set up yet
- Just want the GSPC scores

## Mode 2: With local TS (full SCITT, offline)

Best for: testing, evaluation pipelines that want cryptographic attestation without network.

```python
from inspect_ai import Task, eval
from csoai_scitt_ts import TransparencyService
from inspect_gspc_scitt import gspc_scitt_scorer
from pathlib import Path

@task
def local_scitt_eval():
    # Create or open the local TS
    ts_key = Path("keys/ts-key.pem").read_bytes()
    ts = TransparencyService(
        db_path="data/scitt.db",
        log_private_key_pem=ts_key,
    )

    return Task(
        dataset=...,
        solver=generate(),
        scorer=gspc_scitt_scorer(
            signing_key_path="keys/card-seed.b64",
            ts_service=ts,                        # local TS
        ),
    )

results = eval(local_scitt_eval())
```

**What you get:**

- Everything in score-only mode, PLUS:
- SCITT statement generated (COSE_Sign1)
- TS appends to its local Merkle log (SQLite)
- Receipt with Merkle inclusion proof
- All `metadata.scitt` fields populated
- ~6ms per sample

**Useful when:**

- Testing your eval + SCITT setup
- Running in CI/CD where you don't want network calls
- Need full auditability but can't reach an external TS

## Mode 3: With remote TS (production)

Best for: production deployment where multiple machines register to a shared TS.

```python
from inspect_ai import Task, eval
from inspect_gspc_scitt import gspc_scitt_scorer

@task
def prod_eval():
    return Task(
        dataset=...,
        solver=generate(),
        scorer=gspc_scitt_scorer(
            signing_key_path="keys/card-seed.b64",
            ts_url="https://councilof.ai/scitt/v1",
        ),
    )

results = eval(prod_eval())
```

**What you get:**

- Same as local TS mode
- Statements get registered remotely
- Network round-trip adds ~50ms per sample
- High availability (if you set up multiple TSes behind a proxy)

**Useful when:**

- Production with multiple eval runners
- Cross-org attestation (your evals registered on someone else's TS)
- Want external Bitcoin-anchoring or similar

## Switching modes

The same scorer config can work across all three modes by changing just one parameter:

```python
# Score-only
scorer = gspc_scitt_scorer(signing_key_path="keys/card.b64")

# Local TS
scorer = gspc_scitt_scorer(
    signing_key_path="keys/card.b64",
    ts_service=ts,
)

# Remote TS
scorer = gspc_scitt_scorer(
    signing_key_path="keys/card.b64",
    ts_url="https://councilof.ai/scitt/v1",
)
```

## Shared key setup

All three modes need an Ed25519 signing key. Generate once and reuse:

```bash
# Create a key
python -c "
from nacl.signing import SigningKey
from base64 import b64encode
sk = SigningKey.generate()
seed = bytes(sk)
print('Public key:', b64encode(sk.verify_key.encode()).decode())
print('Seed (save this!):', b64encode(seed).decode())
" > keys/card.b64
```

This seed serves as both the GSPC receipt signing key AND the SCITT issuer key — same algorithm (Ed25519), same key pair.

## Inspect's own options

The scorer works with all of Inspect's standard options:

```python
results = eval(
    my_eval(),
    model="gpt-4o",
    log_dir="logs/",
    max_samples=100,                 # limit how many to score
    fail_on_error=False,             # don't fail eval if TS errors
    # ... any other Inspect options
)
```

## When the TS errors

The scorer **never fails your eval** because of SCITT issues. If the TS is down:

```python
# Sample's metadata will look like:
{
    "scitt": {
        "version": "rfc9943",
        "mode": "error",
        "error": "urllib.error.URLError: Connection refused",
        "entry_id": None,
        "receipt": None,
        # ... rest of fields still populated where possible
    }
}
```

The GSPC score is still valid. You can retry the SCITT registration later by post-hoc scoring.

## Running with `--retry-on-error`

Inspect has retry support. Combine with SCITT for resilient evals:

```python
results = eval(
    my_eval(),
    retry_on_error=2,  # retry transient TS errors
)
```

## Performance tip: batched SCITT registration

If you have very high throughput (1000+ samples), the network round-trip dominates. Two options:

1. **Use local TS** during the eval, sync to remote TS periodically
2. **Use a queue** that batches registrations

```python
# Local TS during eval
ts_local = TransparencyService(db_path="local.db", log_private_key_pem=ts_key)

scorer = gspc_scitt_scorer(
    signing_key_path="keys/card.b64",
    ts_service=ts_local,
)

# Periodically, sync to remote TS
def sync_to_remote():
    # Pull all entries from local
    # Push them to remote TS
    # ...
```

## Inspect CLI with SCITT

Run an existing eval log through SCITT without modifying the eval:

```bash
# Score-only mode
inspect score logs/old.eval --scorer inspect_gspc_scitt/gspc_scitt_scorer

# With local TS (via plugin config)
INSPECT_PLUGINS=inspect_gspc_scitt \
inspect score logs/old.eval --scorer inspect_gspc_scitt/gspc_scitt_scorer
```

Useful for retroactive attestation.

## See also

- [Quick Start](../getting-started/quickstart.md) — minimal example
- [Examples: With Local TS](../examples/local-ts.md) — full pipeline
- [Examples: With Remote TS](../examples/remote-ts.md) — production pattern
