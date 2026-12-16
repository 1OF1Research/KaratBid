#!/bin/sh
# Real-WASM upgrade proof. No wallet or chain call; the first run fetches
# locked crates online. Dedicated build directories, never the release.
# Builds v1 from this repository and a test-only v2 (SCHEMA_VERSION 1 -> 2,
# same storage layout) with the genuine Stellar CLI, then runs the tests.
# STELLAR may name the installed stellar binary; it defaults to `stellar`.
set -eu
STELLAR=${STELLAR:-stellar}
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
# Portable sha256 (stock macOS has no sha256; GNU sed -i differs too).
sha256() { python3 -c 'import hashlib,sys
for p in sys.argv[1:]: print(hashlib.sha256(open(p,"rb").read()).hexdigest(), p)' "$@"; }
# The release WASM being judged must survive this proof byte for byte,
# failed or interrupted included (a migration variant once overwrote it).
RELEASE="$ROOT/target/wasm32v1-none/release/karatbid.wasm"
RELEASE_BEFORE=""; [ -f "$RELEASE" ] && RELEASE_BEFORE=$(sha256 "$RELEASE")
check_release() {
  if [ -n "$RELEASE_BEFORE" ] && [ "$(sha256 "$RELEASE")" != "$RELEASE_BEFORE" ]; then
    echo "proof changed the release WASM" >&2; exit 1
  fi
}
trap check_release EXIT

"$STELLAR" --version | head -n 1
(cd "$ROOT" && CARGO_TARGET_DIR="$ROOT/target/upgrade-proof-base" "$STELLAR" contract build --package karatbid)
V1="$ROOT/target/upgrade-proof-base/wasm32v1-none/release/karatbid.wasm"

V2SRC="$ROOT/target/upgrade-v2-src"
rm -rf "$V2SRC"
mkdir -p "$V2SRC"
# Source only: no target, no this proof crate, no snapshots.
(cd "$ROOT" && tar cf - --exclude=./target --exclude=./.git --exclude=./upgrade-proof \
  --exclude='*/test_snapshots' .) | (cd "$V2SRC" && tar xf -)
# The one test-only change, checked to have landed exactly once.
python3 -c 'import sys; p=sys.argv[1]; s=open(p).read(); a="pub const SCHEMA_VERSION: u32 = 1;"; assert s.count(a)==1; open(p,"w").write(s.replace(a,"pub const SCHEMA_VERSION: u32 = 2;"))' "$V2SRC/contracts/karatbid/src/lib.rs"
grep -qx 'pub const SCHEMA_VERSION: u32 = 2;' "$V2SRC/contracts/karatbid/src/lib.rs"
if diff -r --exclude=target --exclude=.git --exclude=upgrade-proof --exclude=test_snapshots \
     "$ROOT" "$V2SRC" | grep -c '^[<>]' | grep -qx 2; then :; else
  echo "v2 source differs from v1 by more than the schema constant" >&2; exit 1
fi
(cd "$V2SRC" && CARGO_TARGET_DIR="$ROOT/target/upgrade-proof-variant" "$STELLAR" contract build --package karatbid)
V2="$ROOT/target/upgrade-proof-variant/wasm32v1-none/release/karatbid.wasm"

cmp -s "$V1" "$V2" && { echo "v1 and v2 WASM are identical" >&2; exit 1; } || true
sha256 "$V1" "$V2"
KARATBID_V1_WASM="$V1" KARATBID_V2_WASM="$V2" \
  CARGO_TARGET_DIR="$ROOT/target/upgrade-proof-tests" cargo test --locked --manifest-path "$ROOT/upgrade-proof/Cargo.toml" -- --nocapture
