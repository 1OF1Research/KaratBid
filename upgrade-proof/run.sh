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
trap 'exit 130' INT
trap 'exit 143' TERM

"$STELLAR" --version | head -n 1
(cd "$ROOT" && CARGO_TARGET_DIR="$ROOT/target/upgrade-proof-base" "$STELLAR" contract build --package karatbid)
V1="$ROOT/target/upgrade-proof-base/wasm32v1-none/release/karatbid.wasm"

V2SRC="$ROOT/target/upgrade-v2-src"
rm -rf "$V2SRC"
mkdir -p "$V2SRC"
# Only the tracked inputs the build reads: no target, caches,
# environments, snapshots, client, web, evidence or untracked material.
# An intermediate archive, not a pipe, so a copy fault on either side
# stops the proof under set -e.
INPUTS="Cargo.toml Cargo.lock rust-toolchain.toml contracts tools"
COPY_TAR="$ROOT/target/upgrade-v2-src.tar"
(cd "$ROOT" && tar cf "$COPY_TAR" --exclude='*/test_snapshots' --exclude='*/target' $INPUTS)
(cd "$V2SRC" && tar xf "$COPY_TAR")
rm -f "$COPY_TAR"
# The one test-only change, checked to have landed exactly once.
python3 -c 'import sys; p=sys.argv[1]; s=open(p).read(); a="pub const SCHEMA_VERSION: u32 = 1;"; sys.exit("schema constant not found exactly once") if s.count(a)!=1 else None; open(p,"w").write(s.replace(a,"pub const SCHEMA_VERSION: u32 = 2;"))' "$V2SRC/contracts/karatbid/src/lib.rs"
grep -qx 'pub const SCHEMA_VERSION: u32 = 2;' "$V2SRC/contracts/karatbid/src/lib.rs"
DIFFLINES=$(for p in $INPUTS; do
  diff -r --exclude=test_snapshots --exclude=target "$ROOT/$p" "$V2SRC/$p" || true
done | grep -c '^[<>]' || true)
[ "$DIFFLINES" -eq 2 ] || {
  echo "v2 source differs from v1 by more than the schema constant" >&2; exit 1; }
(cd "$V2SRC" && CARGO_TARGET_DIR="$ROOT/target/upgrade-proof-variant" "$STELLAR" contract build --package karatbid)
V2="$ROOT/target/upgrade-proof-variant/wasm32v1-none/release/karatbid.wasm"

cmp -s "$V1" "$V2" && { echo "v1 and v2 WASM are identical" >&2; exit 1; } || true
sha256 "$V1" "$V2"
KARATBID_V1_WASM="$V1" KARATBID_V2_WASM="$V2" \
  CARGO_TARGET_DIR="$ROOT/target/upgrade-proof-tests" cargo test --locked --manifest-path "$ROOT/upgrade-proof/Cargo.toml" -- --nocapture
