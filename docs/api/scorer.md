# `gspc_scitt_scorer`

The main scorer function.

## Signature

```python
from inspect_gspc_scitt import gspc_scitt_scorer

@scorer(metrics=[gspc_mean(), stderr()])
def gspc_scitt_scorer(
    signing_key_path: str | None = None,
    include_receipt: bool = True,
    ts_url: str | None = None,
    ts_service: Any | None = None,
    scitt_issuer: str = "did:web:csoai.org#card-attestation-1",
) -> Scorer:
    ...
```

## Parameters

| Name | Type | Default | Description |
|------|------|---------|-------------|
| `signing_key_path` | `str` or `None` | `None` | Path to Ed25519 seed file (base64 32 bytes) or PEM. If `None`, ephemeral key is generated each run. |
| `include_receipt` | `bool` | `True` | Whether to sign and embed the receipt. If `False`, the GSPC scores are still produced but no SCITT statement is created. |
| `ts_url` | `str` or `None` | `None` | URL of a remote SCRAPI-compatible TS. Either `ts_url` or `ts_service` (or neither) is required for registration. |
| `ts_service` | `TransparencyService` or `None` | `None` | A local TS instance. Takes precedence over `ts_url`. |
| `scitt_issuer` | `str` | `"did:web:csoai.org#card-attestation-1"` | CWT issuer claim for the SCITT statement. Should match your DID document. |

## Returns

A `Scorer` instance compatible with Inspect's `@scorer` protocol. When added to a `Task`, it scores each sample's model output.

## What it returns per sample

An Inspect `Score` with:

```python
Score(
    value=float,                   # GSPC composite (0.0–1.0)
    answer=str,                    # First 500 chars of model output
    explanation=str,               # Per-axis breakdown + SCITT registration status
    metadata={
        "gspc_axes": dict,         # 8-axis scores
        "gspc_composite": float,
        "gspc_version": str,
        "gspc_axis_definitions": dict,
        "gspc_receipt": dict,      # The signed GSPC receipt (if include_receipt)
        "scitt": {                 # SCITT metadata (if registration attempted)
            "version": "rfc9943",
            "statement": str,      # base64 COSE_Sign1
            "entry_id": int,       # null if not registered
            "tree_size": int,
            "mode": str,           # "local" | "remote" | "none" | "error"
            "issuer": str,         # from scitt_issuer param
            "receipt": str,        # base64 COSE_Sign1 receipt (if registered)
        },
    }
)
```

## Modes

The scorer has three modes based on parameters:

### Score-only mode (no SCITT)

```python
scorer = gspc_scitt_scorer(signing_key_path="keys/card.seed")
```

- GSPC scores calculated
- Ed25519 receipt generated
- No SCITT statement created
- `metadata.scitt` is absent
- Fastest (~6ms per sample)
- Use case: development, or when you don't have a TS yet

### Local TS mode

```python
ts = TransparencyService(db_path="scitt.db", log_private_key_pem=ts_key)
scorer = gspc_scitt_scorer(
    signing_key_path="keys/card.seed",
    ts_service=ts,
)
```

- Everything in score-only mode, PLUS:
- SCITT statement created and registered
- Local SQLite-backed TS appends to Merkle log
- Receipt (with inclusion proof) generated
- `metadata.scitt.receipt` populated
- ~6ms per sample
- Use case: testing, offline operation, single-machine deployments

### Remote TS mode

```python
scorer = gspc_scitt_scorer(
    signing_key_path="keys/card.seed",
    ts_url="https://councilof.ai/scitt/v1",
)
```

- Everything in local TS mode, but:
- HTTP POST to remote SCRAPI endpoint
- Network round-trip adds ~50ms per sample
- Use case: production, multi-host deployments

## Error handling

The scorer NEVER fails because of SCITT-related errors. If wrapping or registration fails, it:

1. Logs the error to `metadata.scitt.error`
2. Sets `metadata.scitt.mode` to `"error"`
3. Still produces GSPC scores
4. Returns a valid Inspect `Score`

This means a TS outage doesn't break your eval pipeline.

```python
score = sample.scores["gspc_scitt_scorer"]
if score.metadata.get("scitt", {}).get("mode") == "error":
    print(f"SCITT failed: {score.metadata['scitt'].get('error')}")
    # The GSPC scores are still valid:
    print(f"  GSPC composite: {score.value}")
```

## Metrics

The scorer registers two metrics:

1. **`gspc_mean()`** — mean of composite scores across samples
2. **`stderr()`** — standard error of composite scores

Both are computed automatically by Inspect.

## Key format

`signing_key_path` accepts either:

- **Base64 seed** (preferred for inspect-gspc-scorer compatibility):
  ```
  AbCdEf123...   (43 chars of base64 = 32 byte seed)
  ```
  Generate with: `python -c "from nacl.signing import SigningKey; from base64 import b64encode; print(b64encode(bytes(SigningKey.generate())).decode())"`

- **PEM file**:
  ```
  -----BEGIN PRIVATE KEY-----
  MC4CAQAwBQYDK2VwAgE...
  -----END PRIVATE KEY-----
  ```

The scorer auto-detects which format is in use.

## Examples

See:

- [Quick Start](../getting-started/quickstart.md) — basic usage
- [Examples: Basic](../examples/basic.md) — 3 modes side-by-side
- [Examples: With Remote TS](../examples/remote-ts.md) — production deployment

## See also

- [Bridge API](bridge.md) — for programmatic use without Inspect
- [Metadata API](metadata.md) — the structure of the score metadata
