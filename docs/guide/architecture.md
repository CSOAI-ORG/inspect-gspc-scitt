# Architecture

## How `inspect-gspc-scitt` fits together

This package is a bridge between three existing pieces of infrastructure:

```
┌─────────────────────────────────────────────────────────────────────┐
│                                                                      │
│   Inspect AI (UK AISI evaluation framework)                          │
│   ┌──────────────────────────────────────────────────┐               │
│   │  @task def my_eval():                            │               │
│   │      return Task(                                │               │
│   │          scorer=gspc_scitt_scorer(...)           │  ◀── You     │
│   │      )                                           │               │
│   └──────────────────────────────────────────────────┘               │
│                                                                      │
└─────────────────────────────────────────────────────────────────────┘
                              │
                              ▼
        ┌─────────────────────────────────────────────┐
        │          inspect-gspc-scitt                  │
        │                                              │
        │   1. Reuse inspect-gspc-scorer's           │
        │      AXES + scoring logic                   │
        │                                              │
        │   2. Wrap receipt as COSE_Sign1              │
        │      (RFC 9052, EdDSA alg -8)                │
        │                                              │
        │   3. Register with TS                       │
        │      (csoai-scitt-ts, local or remote)       │
        │                                              │
        │   4. Attach SCITT receipt to score metadata │
        │                                              │
        └─────────────────────────────────────────────┘
              │                │                  │
              ▼                ▼                  ▼
    ┌─────────────────┐  ┌──────────────┐  ┌────────────┐
    │inspect-gspc-    │  │csoai-scitt-  │  │ Remote TS  │
    │  scorer         │  │  ts          │  │ (SCRAPI)   │
    │ (regex-based    │  │ (SQLite +    │  │            │
    │  8-axis scoring)│  │  Merkle log) │  │            │
    └─────────────────┘  └──────────────┘  └────────────┘
```

## The data flow per sample

For each Inspect sample scored:

### Step 1: Score

```python
axes = _score_all_axes(output_text)
composite = _composite_score(axes)
```

This uses [inspect-gspc-scorer](https://pypi.org/project/inspect-gspc-scorer/)'s regex-based scoring across 8 axes. ~2ms per sample.

### Step 2: Sign receipt

```python
receipt = sign_receipt(
    axes=axes, composite=composite,
    eval_id=state.sample_id,
    task=state.input_text[:120],
    model=state.model,
    signing_key=key,
)
```

Produces a `GSPCReceipt` with raw Ed25519 signature over canonical JSON.

### Step 3: Wrap as SCITT Statement

```python
statement = receipt_to_scitt_statement(
    receipt_dict,  # asdict from GSPCReceipt
    private_key_pem=key_pem,  # SAME key, PEM format
    issuer="did:web:csoai.org#card-attestation-1",
)
```

This wraps the receipt in COSE_Sign1 (RFC 9052):
- Algorithm: EdDSA (`-8`)
- Content type: `application/vnd.csoai.gspc-receipt+json`
- CWT claims: `iss` (issuer) + `sub` (eval_id)
- Payload: the receipt's canonical JSON bytes

Same key signs both. Same algorithm. One more layer.

### Step 4: Register with TS

```python
result = ts.register(statement)
```

If `ts_service` is a local `csoai_scitt_ts.TransparencyService`:

```python
result = ts_service.register(statement)
```

If `ts_url` is given: HTTP POST to `{ts_url}/entries`.

Both return:
- `entry_id` — tree position
- `tree_size` — N+1 after registration
- `leaf_hash_hex` — for verification
- `receipt` — COSE_Sign1 with Merkle inclusion proof

### Step 5: Build metadata

```python
metadata = {
    "gspc_axes": axes,
    "gspc_composite": composite,
    "gspc_receipt": receipt_dict,
    "scitt": {
        "version": "rfc9943",
        "statement": base64.b64encode(statement).decode(),
        "entry_id": result.entry_id,
        "tree_size": result.tree_size,
        "mode": "local" | "remote" | "none",
        "issuer": "did:web:csoai.org#card-attestation-1",
        "receipt": base64.b64encode(result.receipt).decode(),
    },
}
```

Returned as Inspect's `Score.metadata`.

## What goes in vs what comes out

**Input:** the model output text from an Inspect sample.

**Output:** an Inspect `Score` with:

| Field | Type | Content |
|-------|------|---------|
| `value` | `float` | GSPC composite score (0.0–1.0) |
| `answer` | `str` | First 500 chars of model output |
| `explanation` | `str` | Per-axis breakdown + SCITT registration info |
| `metadata` | `dict` | All detailed data (axes, receipt, SCITT metadata) |

A complete per-sample inspection can reconstruct:
- The 8 axis scores from `metadata.gspc_axes`
- The GSPC receipt from `metadata.gspc_receipt`
- The SCITT statement from `metadata.scitt.statement` (base64 COSE)
- The SCITT receipt from `metadata.scitt.receipt` (base64 COSE)
- The tree position from `metadata.scitt.entry_id` and `metadata.scitt.tree_size`

Enough to verify offline, 6 months from now, with just the public keys.

## Why we're not replacing inspect-gspc-scorer

The base scorer (no SCITT) is useful on its own — it's what most users want. Adding SCITT would:

- Add `scitt-cose` and `csoai-scitt-ts` as hard dependencies (large surface)
- Make every eval slower (the SCITT COSE wrapping costs ~1ms)
- Force all users to deal with TS key management

By keeping the SCITT layer as a separate package, we let users opt in. Most users get fast scoring. Advanced users get standards-track attestation.

The `gspc_scitt_scorer` is essentially a **composing decorator**: it wraps the base scoring logic with SCITT registration. The base logic stays untouched.

## Performance

Per sample on a typical laptop:

| Step | Time |
|------|------|
| Score 8 axes | ~2 ms |
| Sign GSPC receipt (Ed25519) | ~0.1 ms |
| COSE wrapping | ~0.5 ms |
| TS registration (local) | ~3 ms |
| TS registration (remote) | ~50 ms (network-bound) |
| **Total (local)** | ~6 ms |
| **Total (remote)** | ~55 ms |

For an eval with 100 samples: ~600ms local, ~5.5s remote. Acceptable for most workflows.

## See also

- [SCITT Integration](scitt-integration.md) — how the RFC 9943 mapping works
- [API: Scorer](../api/scorer.md) — full API reference
