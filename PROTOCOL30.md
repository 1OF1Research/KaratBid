# Protocol 30 (Bell) in KaratBid

Protocol 30 carries exactly three CAPs. Sources: SDF's Bell upgrade guide
(https://stellar.org/blog/developers/bell-protocol-30-upgrade-guide) and
protocol upgrades page (https://stellar.org/protocol-upgrades), read
2026-12-16. All three are integrated where they truthfully fit, and all three were
proved in the 2026-12-16 testnet journeys recorded in TESTNET.md (the
table names run 1; the shipped safety client repeated the W settle,
ML-DSA proposal and cancel, and millisecond audit fresh the same
evening, settle
`b18c3c52c79e916118341d558bf9b3f3c33ab5443a74eb259eaba148486f0b0f` at
ledger 6288063, labelled mock and TESTDOLLAR, controlled accounts, no
users or pilot; raw receipts for its 27 journey transactions were
collected read-only afterwards, TESTNET.md bounds).

W reconciliation leads, because it is the one a reader can check end to
end: the settlement transaction pays the seller-designated muxed W
payout and marks the batch Sold, the token transfer event carries
`to_muxed_id` 1 and the exact quoted net after three stated deductions,
funds pool in the seller-owned payout contract, and the owner
withdrawal to the seller is a separate transaction. The id is
attribution, neither unique nor a sub-balance. ML-DSA applies to
upgrade proposals only — never accounts, funds or settlement — and
milliseconds order ledgers, never transactions inside one ledger.
Those two support the record; they are not the product.

| CAP | Mechanism in KaratBid | Proof in this repo | Journey proof (TESTNET.md) | Bounds |
|---|---|---|---|---|
| CAP-0084 muxed contract (W) addresses | `create_lot_with_payout` lets the seller name any `MuxedAddress`; the shipped shape is one seller-owned `contracts/payout-account` with a seller-chosen 64-bit id (concurrent lots can shift a guessed lot id). The lot stores plain address + id + full strkey (a W cannot own data or sit in a data key); settlement rebuilds the exact destination, transfers to it, and checks the exact balance gain on the underlying address. KaratBid itself is refused as payout | Tests: W payout settles exact net to the payout contract, the token transfer event carries id 424242, seller/KaratBid balances stay 0, owner-only withdraw; plain seller default; short transfer to a W payout fails whole; `scripts/muxed-w.py` strkey checked against the SDK parser | Payout account CBQQZ6VZZTMEXMFKZR2YUYBJRZ6I275455YTAMZPWDYZW462JODZMGOP deployed; lot 1 settled f646b05883c4cdd63322e0c65eb7f27e23ae83d59dd85cad70202f7d0e40e096 to its W address with id 1; In each saved settlement the Horizon contract credit contains `contract_muxed` and `contract_muxed_id` equal to the W address and string '1' respectively. The RPC transfer event carries numeric `to_muxed_id` 1. Its recipient topic is the underlying payout contract. The ID attributes the transfer and creates no separate balance. owner withdraw followed | The id is attribution in the transfer event, not an enforced sub-balance: funds pool in the seller's account and only its owner moves them. No escrow or custody by KaratBid. A buyer equal to the payout is refused, since no exact gain could show |
| CAP-0087 ML-DSA host functions | `propose_upgrade` needs the named admin's authorisation **and** an ML-DSA-44 signature verified by `env.crypto().ml_dsa_44_verify` against the 1312-byte key fixed at `init`. FIPS 204 context `karatbid-upgrade-v1`; message binds this contract's strkey, the 32 wasm-hash bytes and a monotonic nonce (`upgrade_message`, `upgrade_nonce`). Each accepted proposal consumes the nonce. Off-chain half: `tools/upgrade-signer` (RustCrypto `ml-dsa`, the crate soroban-sdk 30 tests with; seed file path named by the caller, never in the repo) | Tests: good signature proposes; wrong hash, corrupted, wrong key, wrong contract, signature-without-admin and replay-after-cancel all fail; failed proposals consume no nonce; contract and signer message bytes match. Real-WASM upgrade/migration proofs propose through this same gate | Init with a generated key; signed proposal fc0b0237973261394206c45b6d9bef210d1f76c6e1f06267ab381a489d6793c8 (nonce 0 to 1, fee 205,041 stroops testnet XLM, ML-DSA cost inside it, not isolated), cancel fef0f15abc3aa9e6c90a113d512f5c6e86bbe662ec408728c711bfe91be39c37, never executed; corrupted and replayed signatures refused in live-state simulations | ML-DSA-44 is category 2, the smallest set. Network signatures stay Ed25519: this hardens upgrade control, not accounts or funds. No key rotation function exists, so a lost seed prevents fresh signing, though an already pending approved proposal can survive until cancelled or replaced. A bad signature traps in the host function, by design, not an error code |
| CAP-0088 millisecond ledger close times | The contract still reads whole seconds (that is all a transaction sees). `scripts/ledger-ms-audit.py` takes journey transaction hashes or ledgers, decodes `closeTimeMs` from Horizon's `header_xdr` (Horizon itself exposes no millisecond field — checked live 2026-12-16), verifies `closeTime == closeTimeMs // 1000` and the header sequence, and prints ledger order, millisecond gaps and same-whole-second ledgers | Self-test (synthetic signedMs header, mismatch refused) plus a live read-only run 2026-12-16: testnet ledgers 6285952–6285954, protocol 30, arm 3, close_ms …358, 5000 ms gaps. That proves the reader on public testnet, not any KaratBid transaction | Run over all 27 journey hashes: all protocol 30, arm 3, close-time and sequence verified, no same-whole-second pair; table in TESTNET.md | Milliseconds order ledgers, never transactions inside one ledger. Cadence is still about 5 seconds; no faster-ledger or sub-second claim |

## Same-whole-second review (CAP-0088)

Consecutive ledgers may now report the same whole-second timestamp.
Nothing in KaratBid assumes the timestamp strictly increases: lot and
offer expiry compare `now >= expires_at`, an offer must expire strictly
after `now`, feed age and future-skew are second bounds, and the upgrade
delay is an eta comparison — a repeated second changes none of their
meanings, it only means two ledgers can sit on the same side of a bound.
Storage life is the real sensitivity, and the constants must be read
as a pair. KaratBid and the payout account call
`extend_ttl(300_000, 400_000)`: the threshold is 300,000 ledgers and
the target 400,000. Measured in the contract suite
(`ttl_threshold_equality_and_just_over`): a write at exactly 300,000
ledgers remaining extends the entry to 400,000, and a write at 300,001
does not extend it at all. A write does not always reset the
lifetime — a write to an entry just over the threshold leaves it just
over the threshold. The arithmetic, stated at both ends: a full
400,000 ledgers at 3.024 seconds per ledger covers exactly 14 days,
while a shared entry just over 300,000 at 3.5 seconds has about 12.15
days, short of a maximum-length 14-day lot. So the honest bound is the
near-threshold case, not the full target, and the shortest real
dependency decides: the labelled mock uses 100,000 / 200,000, and the
recorded lifetimes in TESTNET.md put the mock and TESTDOLLAR instances
well before KaratBid. No continuous uptime or restoration is promised:
one keeper pass succeeded on the 2026-12-16 safety run (11 entries
extended to 400000 ledgers, TESTNET.md), which is one dated pass, and
extension is not restoration.

## Older, Protocol 30, unproven

- **Older, not Bell:** SEP-40 oracle reads, the Stellar Asset Contract
  settlement transfer, the one-day delayed upgrade with cancel, muxed M
  accounts, and address credentials (CAP-71-02, Protocol 27 — a
  client/CLI concern, no contract code here).
- **Protocol 30:** the three rows above, on soroban-sdk 30.0.0.
- **Proved on testnet 2026-12-16 (TESTNET.md):** the full controlled
  journey, W attribution as saved (In each saved settlement the Horizon contract credit contains `contract_muxed` and `contract_muxed_id` equal to the W address and string '1' respectively. The RPC transfer event carries numeric `to_muxed_id` 1. Its recipient topic is the underlying payout contract. The ID attributes the transfer and creates no separate balance.), an ML-DSA proposal and cancel (verification cost inside
  the 205,041-stroop fee, not isolated), and the millisecond audit.
- **Still unproven:** any mainnet KaratBid transaction, an executed
  upgrade, a plain-seller or classic M lot on a chain (tests only),
  users, volume,
  and every bound in README.
