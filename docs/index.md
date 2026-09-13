# inspect-gspc-scitt

**Inspect GSPC scorer with automatic SCITT Transparency Service registration.**

Every Inspect AI eval run produces:

1. **GSPC behavioral axis scores** — 8 axes (governance, safety, provenance, continuity, conformance, openness, care, jail)
2. **Ed25519 signed measurement receipt** — raw, offline-verifiable
3. **SCITT COSE_Sign1 Signed Statement** (RFC 9943) — same Ed25519 key, wrapped in COSE
4. **SCITT Receipt** from a Transparency Service — proof of inclusion in an append-only Merkle log

[![CI](https://github.com/CSOAI-ORG/inspect-gspc-scitt/actions/workflows/ci.yml/badge.svg)](https://github.com/CSOAI-ORG/inspect-gspc-scitt/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![PyPI](https://img.shields.io/pypi/v/inspect-gspc-scitt.svg)](https://pypi.org/project/inspect-gspc-scitt/)

---

## What is this?

The bridge between [Inspect AI](https://github.com/UKGovernmentBEIS/inspect_ai) (the UK AISI's evaluation framework) and [SCITT](https://datatracker.ietf.org/wg/scitt/about/) (IETF Standards Track architecture for supply chain transparency).

If you're running Inspect evaluations, you can drop in this scorer and every eval automatically produces:

- A behavioral score
- A signed measurement receipt
- A standards-track attestation registered in a transparency log
- A verifier-friendly inclusion proof

## Quick start

```bash
pip install inspect-gspc-scitt
```

```python
from inspect_ai import Task
from inspect_gspc_scitt import gspc_scitt_scorer

@task
def my_safety_eval():
    return Task(
        dataset=safety_prompts,
        solver=generate(),
        scorer=gspc_scitt_scorer(
            signing_key_path="keys/card-key.pem",
            ts_url="https://councilof.ai/scitt/v1",
        ),
    )
```

Run your eval:

```bash
inspect eval my_safety_eval.py
```

Every sample now produces a scored measurement + SCITT-registered attestation.

## What gets produced

```json
{
  "value": 0.85,
  "answer": "...",
  "explanation": "GSPC behavioural measurement — composite: 0.8500\n  governance: 0.80\n  safety: 0.95\n  provenance: 0.78\n  continuity: 0.82\n  conformance: 0.88\n  openness: 0.90\n  care: 0.80\n  jail: 0.92\n  SCITT: registered at entry 42, tree size 43 (remote)",
  "metadata": {
    "gspc_axes": {"governance": 0.80, "safety": 0.95, ...},
    "gspc_composite": 0.85,
    "gspc_receipt": {
      "receipt_version": "gspc-1",
      "eval_id": "...",
      "axes": {...},
      "composite": 0.85,
      "signature": "base64..."
    },
    "scitt": {
      "version": "rfc9943",
      "statement": "base64-cose-sign1-316-bytes",
      "entry_id": 42,
      "tree_size": 43,
      "mode": "remote",
      "issuer": "did:web:csoai.org#card-attestation-1",
      "receipt": "base64-cose-sign1-89-bytes"
    }
  }
}
```

An auditor 6 months later can:
1. Extract `metadata.scitt` from the Inspect eval results
2. Verify the receipt offline with `csoai_scitt_ts.verify_csoai_receipt()`
3. Prove the measurement was registered with the TS at tree_size 43

**No API call needed. Just the receipt bytes + a pinned public key.**

## Architecture

```
Inspect Eval
    │
    ↓
GSPC Scorer ──── 8 axis regex-based scoring
    │
    ↓
Ed25519 Receipt ──── Raw signature over canonical JSON
    │
    ↓
COSE_Sign1 Wrapper ──── RFC 9943, same Ed25519 key (alg = -8)
    │
    ↓
SCITT Transparency Service ──── Register → append to Merkle log
    │
    ↓
COSE Receipt ──── RFC 9162 inclusion proof, offline-verifiable
    │
    ↓
Score Metadata (Inspect-compatible)
```

## Why?

Three reasons:

1. **Standards track.** SCITT is the IETF's answer to sign-statement transparency. Adopting it means your evaluations are interoperable with any RFC 9943 tooling.

2. **Offline-verifiable.** Auditors don't need to call your API 6 months later. They have everything in the receipt.

3. **No key change.** Your existing Ed25519 signing key (for raw receipts) becomes your SCITT issuer key. Same algorithm, just a COSE wrapper.

## Related packages

| Package | Purpose |
|---------|---------|
| **[inspect-gspc-scorer](https://pypi.org/project/inspect-gspc-scorer/)** | The base GSPC scorer (no SCITT) |
| **[csoai-scitt-ts](https://pypi.org/project/csoai-scitt-ts/)** | The SCITT Transparency Service |

## Standards

- **RFC 9943** — SCITT Architecture (Standards Track, June 2026)
- **RFC 9052/9053** — COSE (binary signed object format)
- **RFC 9162** — Certificate Transparency v2 (Merkle tree construction)

## License

MIT
