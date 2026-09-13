# With a Remote TS

Production deployment with a SCRAPI-compatible Transparency Service.

## Architecture

```
┌──────────────────┐     ┌──────────────────┐     ┌──────────────────┐
│   Eval Runner 1   │     │   Eval Runner 2   │     │   Eval Runner N   │
│  Inspect eval      │     │                    │     │                    │
│  gspc_scitt_scorer │     │                    │     │                    │
└────────┬─────────┘     └────────┬─────────┘     └────────┬─────────┘
         │                        │                        │
         │  POST /scitt/v1/entries│                        │
         │  (COSE_Sign1)          │                        │
         └────────────────────────┼────────────────────────┘
                                  │
                                  ▼
                  ┌──────────────────────────┐
                  │  SCRAPI Transparency Service │
                  │  (councilof.ai/scitt/v1)    │
                  │  - Verify issuer sig        │
                  │  - Check registration policy│
                  │  - Append to Merkle log    │
                  │  - Return receipt           │
                  └──────────────────────────┘
                                  │
                                  ▼
                  ┌──────────────────────────┐
                  │  Bitcoin anchoring         │
                  │  (optional, via OTS)        │
                  │  - Periodic Merkle root    │
                  │  - Bitcoin block hash      │
                  └──────────────────────────┘
```

## Use in Inspect

```python
from inspect_ai import Task, eval
from inspect_gspc_scitt import gspc_scitt_scorer

# Production config
SCORER = gspc_scitt_scorer(
    signing_key_path="keys/card.b64",                # CSOAI signing key
    ts_url="https://councilof.ai/scitt/v1",         # public SCRAPI endpoint
)

@task
def prod_eval():
    return Task(
        dataset=...,
        solver=generate(),
        scorer=SCORER,
    )

results = eval(prod_eval(), fail_on_error=False)
```

That's it. Each sample's score gets a SCITT receipt that an auditor can verify against `councilof.ai`'s pinned TS public key.

## SCRAPI endpoint contract

The TS must implement these endpoints (per [draft-ietf-scitt-scrapi](https://datatracker.ietf.org/doc/draft-ietf-scitt-scrapi/)):

| Method | Path | Body | Response |
|--------|------|------|----------|
| POST | `/scitt/v1/entries` | COSE_Sign1 (octet-stream) | 201 + `{entry_id, tree_size, leaf_hash, receipt}` |
| GET | `/scitt/v1/entries/{id}` | — | COSE_Sign1 statement bytes |
| GET | `/scitt/v1/entries/{id}/receipt` | — | COSE_Sign1 receipt bytes |
| GET | `/scitt/v1/tree` | — | `{tree_size, merkle_root, signature}` |
| GET | `/scitt/v1/entries` | — | List of recent entries |
| GET | `/.well-known/scitt.json` | — | Service info (TS public key, supported algs) |

### Request body

```http
POST /scitt/v1/entries HTTP/1.1
Content-Type: application/scitt-statement+cose
Content-Length: 316

<CBOR bytes here>
```

### Response body

```json
{
  "entry_id": 42,
  "tree_size": 43,
  "leaf_hash": "abc123def456...",
  "merkle_root": "fedcba987654...",
  "receipt": "<base64 of COSE_Sign1 receipt>"
}
```

HTTP 201 on success.

## Custom TS URL

You can point at any SCRAPI-compatible TS:

```python
# Test env
scorer = gspc_scitt_scorer(signing_key_path=..., ts_url="http://localhost:8080/scitt/v1")

# Staging
scorer = gspc_scitt_scorer(signing_key_path=..., ts_url="https://staging.scitt.example.com/v1")

# Production
scorer = gspc_scitt_scorer(signing_key_path=..., ts_url="https://scitt.csoai.org/v1")
```

## Your own SCRAPI TS

If you want to run your own TS behind a domain you control:

```bash
# Run csoai-scitt-ts as a service
csoai-scitt-ts serve \
    --db data/scitt.db \
    --key keys/ts-key.pem \
    --port 8080

# Behind nginx for HTTPS
# Behind DNS for your-company-scitt.example.com
```

See the [csoai-scitt-ts docs](https://github.com/CSOAI-ORG/csoai-scitt-ts) for deployment patterns.

## Error handling

The scorer **never fails** on TS errors. Three cases:

### Network timeout

```python
{
    "scitt": {
        "mode": "error",
        "error": "urllib.error.URLError: timed out",
        "entry_id": None,
        "receipt": None,
    }
}
```

The eval continues. The GSPC scores are unaffected.

### HTTP 4xx (bad request)

If your statement has a wrong issuer or content type, the TS may reject it:

```python
{
    "scitt": {
        "mode": "error",
        "error": "HTTP 400: issuer not in registration policy",
        "entry_id": None,
        "receipt": None,
    }
}
```

### HTTP 5xx (server error)

The TS is having issues; the scorer records the error and continues:

```python
{
    "scitt": {
        "mode": "error",
        "error": "HTTP 503: Service Unavailable",
        "entry_id": None,
        "receipt": None,
    }
}
```

## Retry with backoff

For production resilience, wrap your eval in a retry loop:

```python
from inspect_ai import eval
from inspect_gspc_scitt import gspc_scitt_scorer
import time

def run_with_retry(task, max_retries=3, backoff=2.0):
    for attempt in range(max_retries):
        try:
            return eval(task, fail_on_error=False)
        except Exception as e:
            if attempt == max_retries - 1:
                raise
            time.sleep(backoff ** attempt)

# Use a custom scorer that retries on TS errors:
def resilient_scorer(*args, **kwargs):
    scorer = gspc_scitt_scorer(*args, **kwargs)
    original_score = scorer

    def wrapped(state, target):
        score = original_score(state, target)
        if score.metadata.get("scitt", {}).get("mode") == "error":
            # Retry once
            try:
                score = original_score(state, target)
            except Exception:
                pass
        return score

    return wrapped
```

For most cases, the scorer's built-in `fail_on_error=False` on the `eval()` call is enough.

## Pinning the TS public key

When you verify old receipts (months later), you need the TS public key. The TS should publish it at a stable URL:

- **`/.well-known/scitt.json`** — discoverable service info
- **A pinned key inside the client** — for offline verification

For CSOAI, both: the TS public key is in our DID document at `https://csoai.org/.well-known/did.json`.

## When to switch to CCF

If you outgrow a single-instance TS:

- Throughput > 1000 RPS
- Multi-host, geographically distributed
- Need to fail gracefully without data loss
- Want CCF's governance primitives

Consider migrating to Microsoft's `scitt-ccf-ledger` (CCF + AMD SEV-SNP) or DataTrails. Both produce SCITT-compatible receipts, so this package keeps working.

## Security checklist

- [ ] TS uses HTTPS (TLS termination at load balancer)
- [ ] TS public key pinned in your docs / DID document
- [ ] Old receipts remain verifiable even after TS migration
- [ ] Rate limiting on POST /entries (to prevent spam)
- [ ] Network access logs
- [ ] No hardcoded secrets
- [ ] Backup strategy for the SQLite DB (if any local caching)

## See also

- [API: Scorer](../api/scorer.md) — full parameter reference
- [Examples: With Local TS](../examples/local-ts.md) — offline alternative
- [Examples: Basic](../examples/basic.md) — all three modes
