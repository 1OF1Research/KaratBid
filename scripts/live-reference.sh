#!/bin/bash
# Read-only, unsigned mainnet reference check. No funds, no signing:
# --send=no simulates only. Identifiers verified on the wire 2026-12-14
# and pinned here: oracle, XAUM token, RPC endpoint and the public
# passphrase take no environment override, so a stray variable cannot
# quietly point the read at another network or asset. The only caller
# input is a public mainnet account for simulation shape. Every field
# is validated by live-reference-check.py (USD, 8 decimals, resolution,
# strict integers, present in-range full-i128 price, timestamp and age);
# an unsuitable or ambiguous response exits nonzero. Success prints one
# dated, inspectable JSON source record for client/journey.py
# --source-record. Each CLI read is bounded at 60 seconds.
#
#   STELLAR_SOURCE_ACCOUNT=G... bash scripts/live-reference.sh > source-record.json
set -uo pipefail
ORACLE=CBMGLKUQZVSAIL5CPDDAWSUY7MAKXISHMOZEVLMBUWBMFGHRJSR4WYRF
XAUM=CC2RBGYNCFBCVENIDL5BFBWPH4OUZM2UA3OD2K2N54GLMWCC4KWPVAGO
SRC=${STELLAR_SOURCE_ACCOUNT:?set STELLAR_SOURCE_ACCOUNT to any public mainnet account (simulation shape only)}
RPC=https://mainnet.sorobanrpc.com
PASS='Public Global Stellar Network ; September 2015'
invoke() {
  timeout 60 stellar contract invoke --id "$ORACLE" --source-account "$SRC" --send=no \
    --rpc-url "$RPC" --network-passphrase "$PASS" -- "$@"
}
KB_BASE=$(invoke base) || exit 1
KB_DECIMALS=$(invoke decimals) || exit 1
KB_RESOLUTION=$(invoke resolution) || exit 1
KB_LASTPRICE=$(invoke lastprice --asset "{\"Stellar\":\"$XAUM\"}" 2>&1); KB_LASTPRICE_RC=$?
KB_ORACLE_ID=$ORACLE KB_REFERENCE_TOKEN=$XAUM KB_RPC_URL=$RPC
KB_NETWORK_PASSPHRASE=$PASS KB_SOURCE_ACCOUNT=$SRC
export KB_BASE KB_DECIMALS KB_RESOLUTION KB_LASTPRICE KB_LASTPRICE_RC \
  KB_ORACLE_ID KB_REFERENCE_TOKEN KB_RPC_URL KB_NETWORK_PASSPHRASE KB_SOURCE_ACCOUNT
python3 "$(dirname -- "$0")/live-reference-check.py"
