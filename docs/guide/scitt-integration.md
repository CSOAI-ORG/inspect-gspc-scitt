# SCITT Integration

How this package maps to RFC 9943.

## The mapping

| RFC 9943 concept | What we produce | What's in the data |
|-----------------|-----------------|---------------------|
| **Artifact** | A CSOAI measurement card (JSON) | `eval_id`, `model`, `axes`, etc. |
| **Statement** | The card's canonical JSON bytes | `json.dumps(card, sort_keys=True, separators=(',',':'))` |
| **Issuer** | CSOAI (`did:web:csoai.org#card-attestation-1`) | `iss` CWT claim |
| **Signed Statement** | COSE_Sign1 wrapping the statement | `tag 18([protected, unprotected, payload, signature])` |
| **Transparency Service** | `csoai_scitt_ts.TransparencyService` (local) or SCRAPI endpoint (remote) | SQLite-backed append-only Merkle log |
| **Receipt** | COSE_Sign1 with Merkle inclusion proof | `vds=1`, signed by TS key |
| **Transparent Statement** | Signed Statement + Receipts | One COSE_Sign1 with `receipts` in unprotected |
| **Auditor** | Anyone with the receipts + pinned keys | `verify_csoai_receipt()` |

## The issuer (CSOAI)

We declare our identity using a DID (Decentralized Identifier):

```
did:web:csoai.org#card-attestation-1
```

The `did:web:` scheme means: look up `https://csoai.org/.well-known/did.json`. The DID document at that URL lists all our verification keys, including the SCITT TS key.

The fragment `#card-attestation-1` is the specific key used for issuing measurement cards.

## Content type

Every SCITT Signed Statement declares its payload type:

```
application/vnd.csoai.gspc-receipt+json
```

This is a custom media type. CSOAI-prefixed (`vnd.csoai.`) per RFC 6838. When audit tools parse the statement, they use this to know what schema to expect.

## The receipt flow

```
1. Inspect scorer computes GSPC score
2. Signs a GSPC receipt with Ed25519 (already exists)
3. Bridges into SCITT:
     a. Build a COSE_Sign1 envelope around the receipt's canonical JSON
     b. Use the SAME Ed25519 key, algorithm -8, COSE alg "EdDSA"
     c. Add CWT claims (iss, sub) per RFC 9597
4. POST the COSE_Sign1 to a TS:
     a. TS computes leaf hash = SHA-256(0x00 || CBOR(statement))
     b. Appends to Merkle tree
     c. Generates inclusion proof
     d. Signs a COSE receipt containing the proof
     e. Returns {entry_id, tree_size, leaf_hash, receipt}
5. Bridges the receipt into the Inspect score metadata as `metadata.scitt`
6. Inspector or regulator can later:
     a. Pull the eval log
     b. Extract `metadata.scitt`
     c. Run `verify_csoai_receipt()` with the TS public key
     d. Confirm the inclusion proof → exists in the TS at tree_size N
```

## Why Ed25519 specifically?

CSOAI measurement cards are already signed with Ed25519. Using the same algorithm and key for SCITT means:

1. No key rotation needed
2. No signature compatibility issues
3. Existing CSOAI verification tools keep working
4. Every new SCITT statement is also a valid Ed25519 signature on a known payload

The only thing SCITT adds is the COSE envelope, which is just a structured wrapper around the same signature.

## The COSE_Sign1 protected header

Exactly per RFC 9943 §6.1:

```cbor
{
    1: "EdDSA",                                              // alg (RFC 9053, code -8)
    3: "application/vnd.csoai.gspc-receipt+json",            // content_type
    4: h'b5d2...',                                           // kid (8-byte SHA-256 prefix)
    15: {                                                    // CWT claims wrapper (RFC 9597)
        1: "did:web:csoai.org#card-attestation-1",            // iss (issuer)
        2: "eval-2026-09-13-42"                             // sub (subject = eval_id)
    }
}
```

Total protected header size: ~120 bytes.

The signature: 64 bytes (Ed25519).

Total statement size: ~316 bytes.

## COSE_Sign1 unprotected header

For the Transparent Statement, we add:

```cbor
{
    394: [ receipt_1_bytes, receipt_2_bytes, ... ]
}
```

`394` is the COSE label for `receipts`. Adding receipts in the unprotected header means the original signature over the payload still verifies (the receipts are not signed by us).

## What the audit looks like

A regulator (or a computer) verifying an evaluation result:

```python
import json
import base64
from csoai_scitt_ts import verify_csoai_receipt, get_receipts_from_statement

# 1. Pull the eval log
score = eval_log.samples[0].scores["gspc_scitt_scorer"]
scitt_meta = score.metadata["scitt"]

# 2. Verify the issuer signature
from scitt_cose import parse_signed_statement
statement = base64.b64decode(scitt_meta["statement"])
issuer_pub = open("issuer-key.pub.pem", "rb").read()  # from did:web:csoai.org#card-attestation-1
parsed = parse_signed_statement(statement, public_key_pem=issuer_pub)
assert parsed["signature_verified"]
assert parsed["issuer"] == "did:web:csoai.org#card-attestation-1"

# 3. Verify the TS receipt
receipt = base64.b64decode(scitt_meta["receipt"])
statement_bytes = base64.b64decode(scitt_meta["statement"])
import hashlib
leaf_hash = hashlib.sha256(b"\x00" + statement_bytes).hexdigest()
ts_pub = open("ts-key.pub.pem", "rb").read()
v = verify_csoai_receipt(receipt, leaf_hash, ts_pub)
assert v.ok
print(f"✓ Verified at tree_size {v.tree_size}")
```

## Trust model

| Component | Trusts |
|-----------|--------|
| GSPC receipt signature | CSOAI's `card-attestation-1` key → `did:web:csoai.org` HTTPS+CT+DNSSEC → public trust |
| SCITT statement signature | Same as above (same key, same algorithm) |
| Receipt signature | CSOAI's `scitt-ts-1` key → `did:web:csoai.org` (same DID doc) |
| Receipt inclusion proof | Pure math (RFC 9162) — no trust needed |
| Pinned public keys | The TOFU (trust on first use) bootstrap problem |

When you `verify_csoai_receipt()`, you're confirming:

> "The CSOAI TS (identified by the pinned public key) attests that this specific leaf hash was part of the Merkle tree at the claimed tree size."

It does NOT confirm:

- CSOAI's keys were never rotated (separate concern; check the DID document)
- The eval was actually run (Inspect logs are timestamped; cross-check timestamps)
- The model name in the receipt is truthful (trust the issuer signature)

These are out of scope for SCITT. SCITT is **about transparency, not about truth**.

## Standards compliance

This package implements:

- **RFC 9943** §6.1 — COSE_Sign1 structure ✓
- **RFC 9943** §6.3 — Receipt format ✓
- **RFC 9052** — COSE_Sign1 base ✓
- **RFC 9053** — EdDSA algorithm `-8` ✓
- **RFC 9162** — Merkle tree (SHA-256, 0x00/0x01 domain separation) ✓
- **RFC 9597** — CWT claims in COSE headers at label 15 ✓
- **RFC 9598** — DID resolution ✓ (we use did:web)

What we don't implement (deferred to SCRAPI for production):

- **draft-ietf-scitt-scrapi** REST API endpoints
- Registration policy enforcement
- Issuer signature verification at registration time
- Multi-issuer support
- Consistency proofs across log snapshots

## See also

- [RFC 9943 in the csoai-scitt-ts docs](https://github.com/CSOAI-ORG/csoai-scitt-ts#standards-alignment) — the architecture spec
- [API: Bridge](../api/bridge.md) — programmatic access to the same logic
