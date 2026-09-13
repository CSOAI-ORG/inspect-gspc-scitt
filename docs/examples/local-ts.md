# With a Local TS

A complete pattern for using `inspect-gspc-scitt` with a SQLite-backed SCITT Transparency Service.

## Why local?

| Pro | Con |
|-----|-----|
| No network dependency | Single-host only |
| Fastest (~6ms per sample) | Doesn't survive pod migration without backup |
| Test-friendly | Manual backup requirement |
| Perfect for CI/CD | |

If you want offline attestation with full auditability, this is the right mode.

## Setup

```bash
# 1. Install
pip install inspect-gspc-scitt

# 2. Create a TS key (if you don't have one)
openssl genpkey -algorithm ed25519 -out keys/ts-key.pem

# 3. Extract public key for verifiers
openssl pkey -in keys/ts-key.pem -pubout -out keys/ts-key.pub.pem

# 4. Create a card signing key (the same key signs receipts and SCITT)
python -c "
from nacl.signing import SigningKey
from base64 import b64encode
sk = SigningKey.generate()
with open('keys/card.b64', 'w') as f:
    f.write(b64encode(bytes(sk)).decode())
print('Public key:', b64encode(sk.verify_key.encode()).decode())
"
```

## Use in an Inspect eval

```python
from inspect_ai import Task, eval
from csoai_scitt_ts import TransparencyService
from inspect_gspc_scitt import gspc_scitt_scorer
from pathlib import Path

# Setup: create or open the local TS
TS_KEY_PATH = Path("keys/ts-key.pem")
TS_DB_PATH = Path("data/scitt.db")

TS_KEY_PEM = TS_KEY_PATH.read_bytes()

# Creates a new DB if needed, opens existing
TS = TransparencyService(
    db_path=TS_DB_PATH,
    log_private_key_pem=TS_KEY_PEM,
)

# Use the scorer
@task
def safety_eval():
    return Task(
        dataset=safety_prompts,
        solver=generate(),
        scorer=gspc_scitt_scorer(
            signing_key_path="keys/card.b64",
            ts_service=TS,
        ),
    )

results = eval(safety_eval())
print(f"Total tree size: {TS.tree_size}")
```

That's it. Each sample now produces a SCITT-signed measurement.

## Single-machine research workflow

A common pattern for solo research:

```python
# eval_pipeline.py
from csoai_scitt_ts import TransparencyService
from inspect_gspc_scitt import gspc_scitt_scorer
from inspect_ai import Task, eval
from pathlib import Path

# Single TS for all evals
TS = TransparencyService(
    db_path=Path("~/research/scitt.db").expanduser(),
    log_private_key_pem=Path("~/research/keys/ts.pem").read_bytes(),
)

SCORER = gspc_scitt_scorer(
    signing_key_path="~/research/keys/card.b64",
    ts_service=TS,
)

@task
def my_eval():
    return Task(
        dataset=...,
        solver=generate(),
        scorer=SCORER,
    )

eval(my_eval())
```

Run any eval; they all share the same TS.

## Backup the TS

Since the SQLite DB is the source of truth, back it up regularly:

```bash
# On-host backup (consistent snapshot)
sqlite3 data/scitt.db ".backup data/scitt.db.bak"

# Or with Python:
import shutil
shutil.copy("data/scitt.db", "data/scitt.db.bak.$(date +%Y%m%d)")

# Or with rsync (less safe — may catch mid-write):
rsync -av data/scitt.db backup-server:backups/scitt/
```

**Recommended:** use the SQLite `.backup` API or run the backup with the TS stopped.

## Rotation

If you need to rotate the TS key (e.g., for compliance), the receipts issued under the old key are still valid (they prove inclusion at the historical tree state). The integrity comes from the Merkle tree, not the key.

```python
# Issue with old key: receipts remain valid as proof of inclusion at tree_size
# Issue with new key going forward
old_ts = TransparencyService(db_path="scitt.db", log_private_key_pem=OLD_KEY_PEM)
new_ts = TransparencyService(db_path="scitt.db", log_private_key_pem=NEW_KEY_PEM)

# Switch over: now statements get new-key receipts
# Old receipts still verify against OLD_KEY_PEM
# For convenience, the auditor can hold a list of historical TS keys
```

## Multi-process

Single instance, multiple Python processes can `register()` IF each process has its own SQLite DB:

```python
# Process 1
ts1 = TransparencyService(db_path="scitt-1.db", log_private_key_pem=key)
# Process 2
ts2 = TransparencyService(db_path="scitt-2.db", log_private_key_pem=key)

# Periodically merge them into a canonical log
```

This is more work than the simple case. For multi-process, prefer a real SCRAPI implementation (CCF, DataTrails, etc.).

## Reading the SQLite DB directly

For custom analysis, query the DB:

```bash
sqlite3 data/scitt.db "SELECT id, leaf_hash, datetime(created_at, 'unixepoch') FROM entries ORDER BY id DESC LIMIT 10;"
```

```python
import sqlite3
import json

conn = sqlite3.connect("data/scitt.db")
for row in conn.execute("SELECT id, leaf_hash FROM entries ORDER BY id DESC LIMIT 5"):
    print(f"Entry {row[0]}: {row[1][:16]}...")
```

The schema:

```sql
CREATE TABLE entries (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    leaf_hash   TEXT NOT NULL,
    statement   BLOB NOT NULL,
    entry_bytes BLOB NOT NULL,
    created_at  REAL NOT NULL
);
CREATE TABLE tree_state (
    id          INTEGER PRIMARY KEY CHECK (id = 1),
    tree_size   INTEGER NOT NULL,
    root_hex    TEXT NOT NULL
);
```

## When to upgrade to remote

Migrate from local to remote TS when:

- Multiple machines need to register
- You want external auditability (Bitcoin-anchoring, external witnesses)
- You need cross-org attestation
- Your local DB is approaching backup headaches (>10M entries)

For most early-stage research, local is fine.

## See also

- [API: Scorer](../api/scorer.md) — full parameter reference
- [Examples: With Remote TS](../examples/remote-ts.md) — production deployment
- [Examples: Basic](../examples/basic.md) — all three modes
