#!/bin/bash
# Read-only, unsigned mainnet reference check. No funds, no signing:
# --send=no simulates only. Identifiers verified on the wire 2026-12-14.
# Every field is validated by live-reference-check.py (USD, 8 decimals,
# resolution, present in-range full-i128 price, timestamp and age);
# an unsuitable or ambiguous response exits nonzero.
set -uo pipefail
ORACLE=${KARATBID_ORACLE_ID:-CBMGLKUQZVSAIL5CPDDAWSUY7MAKXISHMOZEVLMBUWBMFGHRJSR4WYRF}
XAUM=${KARATBID_REFERENCE_TOKEN:-CC2RBGYNCFBCVENIDL5BFBWPH4OUZM2UA3OD2K2N54GLMWCC4KWPVAGO}
SRC=${STELLAR_SOURCE_ACCOUNT:?set STELLAR_SOURCE_ACCOUNT to any public mainnet account (simulation shape only)}
RPC=${STELLAR_RPC_URL:-https://mainnet.sorobanrpc.com}
PASS=${STELLAR_NETWORK_PASSPHRASE:-Public Global Stellar Network ; September 2015}
invoke() {
  stellar contract invoke --id "$ORACLE" --source-account "$SRC" --send=no \
    --rpc-url "$RPC" --network-passphrase "$PASS" -- "$@"
}
KB_BASE=$(invoke base) || exit 1
KB_DECIMALS=$(invoke decimals) || exit 1
KB_RESOLUTION=$(invoke resolution) || exit 1
KB_LASTPRICE=$(invoke lastprice --asset "{\"Stellar\":\"$XAUM\"}" 2>&1); KB_LASTPRICE_RC=$?
export KB_BASE KB_DECIMALS KB_RESOLUTION KB_LASTPRICE KB_LASTPRICE_RC
python3 "$(dirname -- "$0")/live-reference-check.py"
