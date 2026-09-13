# Installation

## Requirements

- Python 3.10+
- An Ed25519 private key in PEM or base64-seed format (the same one your CSOAI measurements use)
- Either: a local SQLite-backed TS (via `csoai-scitt-ts`) OR a URL of a remote SCITT TS

## Install from PyPI

```bash
pip install inspect-gspc-scitt
```

This pulls in:

- `inspect-ai>=0.3.64` — Inspect AI framework
- `inspect-gspc-scorer>=0.1.0` — The base GSPC scorer
- `csoai-scitt-ts>=0.1.0` — The CSOAI SCITT TS (for local mode)
- `scitt-cose>=0.1.0` — COSE_Sign1 substrate
- `cbor2>=5.6.0` — CBOR encoding
- `cryptography>=42.0` — Ed25519 signing

## Install from source

```bash
git clone https://github.com/CSOAI-ORG/inspect-gspc-scitt.git
cd inspect-gspc-scitt
pip install -e ".[dev]"
```

## Generate a signing key

```bash
# If you don't already have one
python -c "
from nacl.signing import SigningKey
from base64 import b64encode
sk = SigningKey.generate()
print(b64encode(bytes(sk)).decode())
" > keys/card-key.seed
```

Then in your scorer config:

```python
signing_key_path="keys/card-key.seed"  # inspect-gspc-scorer format
```

## Verify installation

```bash
python -c "
from inspect_gspc_scitt import gspc_scitt_scorer
print('OK')
"
```

If you see `OK`, you're ready.

## Next steps

- [Quick Start](quickstart.md) — run your first SCITT-registered eval
