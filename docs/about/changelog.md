# Changelog

All notable changes to `inspect-gspc-scitt` are documented here.

## [0.1.0] — 2026-09-13

### Added
- Initial release
- `gspc_scitt_scorer()` — Inspect scorer with automatic SCITT registration
- `receipt_to_scitt_statement()` — bridge from GSPC receipt to SCITT COSE_Sign1
- `register_and_receipt()` — register with TS, return receipt
- Local TS support via `ts_service=` parameter
- Remote SCRAPI TS support via `ts_url=` parameter
- Inspect `@scorer` entry point: `inspect_gspc_scitt/gspc_scitt_scorer`
- 8 integration tests passing
- CI workflow (multi-Python 3.10–3.13, Ruff lint, automatic PyPI publish)

### Standards compliance
- RFC 9943 (SCITT Architecture, Standards Track, June 2026)
- RFC 9052 (COSE)
- RFC 9053 (EdDSA algorithm `-8`)
- RFC 9162 (Merkle tree, via `csoai-scitt-ts`)
- RFC 9597 (CWT claims in COSE)

### Dependencies
- `inspect-ai>=0.3.64`
- `inspect-gspc-scorer>=0.1.0` (the base scorer)
- `csoai-scitt-ts>=0.1.0` (the local TS)
- `scitt-cose>=0.1.0` (COSE substrate)

### Known limitations
- No registration policy enforcement (uses TS's default)
- Single TS per scorer (no multi-TS fan-out)
- No opaque-error retries (future: add exponential backoff)
