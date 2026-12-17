#!/bin/sh
# Offline, keyless judge check. Python 3.10+ standard library only:
# no network, no keys, no wallet, no chain write, nothing signed.
#
#   sh scripts/judge-check.sh
#
# Scope, exactly: the seven historical evidence files match the digests
# pinned in PROOF.md, the offline journey and keeper verifiers and the
# captured-history replay (all three runs) run on them, mutation
# self-tests (33 / 35 / 35 journey, 14 keeper) and synthetic script
# self-tests pass. Keeper: 12 receipts in a separate dated capture,
# original summary unchanged; not a consensus inclusion proof.
# A digest identifies a copy; it does not certify a network. This does
# not build the Rust contracts, compare a fresh build with the deployed
# WASM, re-check testnet availability, or prove users or demand.
# README.md, "Run it", separates those routes.
set -eu

cd "$(dirname -- "$0")/.."
PYTHONDONTWRITEBYTECODE=1
export PYTHONDONTWRITEBYTECODE

python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else "Python 3.10+ required")'
python3 --version

python3 - <<'PY'
import hashlib
import pathlib
import sys

pinned = {
    "evidence/2026-12-16/manifest.json":
        "9564836a5b085464335877a16b516b138e7ebbc65d4a370d3872427bec520d15",
    "evidence/2026-12-16/client-journey.json":
        "c3374678d3cc4f542ff9fc61ad596f9efed647de02fdb59fa33982859ce614f4",
    "evidence/2026-12-16/client-manifest.json":
        "08657d3e3053694e0994cb5f4960a77a2fdd5ad84571ddd2103f3f593c7ac527",
    "evidence/2026-12-16/client-safety-journey.json":
        "f59e05d8edcf922f0dad2ff12eaeb8075e5bb6372b71523c3a6011a181a6992d",
    "evidence/2026-12-16/client-safety-manifest.json":
        "928686d46a0ef06b532994c9c82dd389d9e102dc413d867a30a8f06e46a8d91b",
    "evidence/2026-12-16/keeper-pass.json":
        "6bb0becd62b5a08185bb4d85d003eab2071c3cc1a77755685ecdd2c4bc363ecb",
    "evidence/2026-12-16/keeper-receipts-captured-2026-12-17.json":
        "d405ec76a24e098295791ae1cb2e3898922c0555d0f6f6704888cecbc691d6e7",
}
for name, want in pinned.items():
    got = hashlib.sha256(pathlib.Path(name).read_bytes()).hexdigest()
    if got != want:
        sys.exit(f"digest mismatch: {name} is {got}, pinned {want}")
    print(f"digest ok: {name} {got}")
PY

python3 scripts/verify-journey.py
python3 scripts/verify-journey.py --self-test
python3 scripts/verify-keeper.py
python3 scripts/verify-keeper.py --self-test
python3 scripts/replay.py
python3 scripts/replay.py --self-test
python3 scripts/replay.py --run client
python3 scripts/replay.py --run client-safety
python3 scripts/check-html-receipt.py
python3 scripts/check-html-receipt.py --self-test
python3 scripts/ledger-ms-audit.py --self-test
python3 scripts/muxed-w.py --self-test
python3 scripts/live-reference-check.py --self-test

echo "judge-check ok: offline evidence and script self-tests only; no build, no network, no keys"
