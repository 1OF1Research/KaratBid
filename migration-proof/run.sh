#!/bin/sh
# Layout-changing upgrade proof. No wallet or chain call; the first run
# fetches locked crates online. A dedicated build directory, never the release. Builds shipped v1 plus five test-only variants (variants.py) with
# the genuine Stellar CLI, sharing one cargo target so only the contract
# crate recompiles per variant, then runs the tests.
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
# Explicitly overridden, whatever the caller exported: variants share
# this one dedicated target and can never land in the release directory.
export CARGO_TARGET_DIR="$ROOT/target/migration-proof-build"
OUT="$ROOT/target/migration-wasm"
mkdir -p "$OUT"

"$STELLAR" --version | head -n 1
(cd "$ROOT" && cargo clean -q -p karatbid --target wasm32v1-none --release && "$STELLAR" contract build --package karatbid)
cp "$CARGO_TARGET_DIR/wasm32v1-none/release/karatbid.wasm" "$OUT/v1.wasm"

# One source path for every variant: a shared cargo target with a different
# path per variant was measured reusing the first variant's WASM whole
# (2026-12-16, five identical hashes), so the path stays and only the
# source under it changes, and distinct hashes are checked below.
for v in added renamed retyped removed migrating; do
  SRC="$ROOT/target/migration-variant-src"
  rm -rf "$SRC"; mkdir -p "$SRC"
  # Only the tracked inputs the build reads, through an intermediate
  # archive so a copy fault on either side stops the proof.
  INPUTS="Cargo.toml Cargo.lock rust-toolchain.toml contracts tools"
  COPY_TAR="$ROOT/target/migration-variant-src.tar"
  (cd "$ROOT" && tar cf "$COPY_TAR" --exclude='*/test_snapshots' --exclude='*/target' $INPUTS)
  (cd "$SRC" && tar xf "$COPY_TAR")
  rm -f "$COPY_TAR"
  python3 "$ROOT/migration-proof/variants.py" "$SRC/contracts/karatbid/src/lib.rs" "$v"
  # Exact expected diff: the one contract source, nothing else.
  CHANGED=$(for p in $INPUTS; do
    diff -rq --exclude=test_snapshots --exclude=target "$ROOT/$p" "$SRC/$p" || true
  done)
  [ "$(printf '%s\n' "$CHANGED" | grep -c .)" -eq 1 ] &&
    case "$CHANGED" in *contracts/karatbid/src/lib.rs*) true;; *) false;; esac || {
    echo "$v changed more than the contract source: $CHANGED" >&2; exit 1; }
  (cd "$SRC" && cargo clean -q -p karatbid --target wasm32v1-none --release && "$STELLAR" contract build --package karatbid)
  cp "$CARGO_TARGET_DIR/wasm32v1-none/release/karatbid.wasm" "$OUT/$v.wasm"
  cmp -s "$OUT/v1.wasm" "$OUT/$v.wasm" && { echo "$v WASM identical to v1" >&2; exit 1; } || true
done
sha256 "$OUT"/*.wasm
[ "$(sha256 "$OUT"/*.wasm | cut -d' ' -f1 | sort -u | wc -l)" -eq 6 ] || {
  echo "variant WASMs are not six distinct builds" >&2; exit 1; }

KARATBID_V1_WASM="$OUT/v1.wasm" KARATBID_ADDED_WASM="$OUT/added.wasm" \
KARATBID_RENAMED_WASM="$OUT/renamed.wasm" KARATBID_RETYPED_WASM="$OUT/retyped.wasm" \
KARATBID_REMOVED_WASM="$OUT/removed.wasm" KARATBID_MIGRATING_WASM="$OUT/migrating.wasm" \
  CARGO_TARGET_DIR="$ROOT/target/migration-proof-tests" cargo test --locked --manifest-path "$ROOT/migration-proof/Cargo.toml" -- --nocapture
