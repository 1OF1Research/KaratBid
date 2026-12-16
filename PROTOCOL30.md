# Protocol 30 (Bell) in KaratBid

Protocol 30 carries exactly three CAPs. Sources: SDF's Bell upgrade guide
(https://stellar.org/blog/developers/bell-protocol-30-upgrade-guide) and
protocol upgrades page (https://stellar.org/protocol-upgrades), read
2026-12-16. All three are integrated where they truthfully fit, and all three were
proved in the 2026-12-16 testnet journey recorded in TESTNET.md.

| CAP | Mechanism in KaratBid | Proof in this repo | Journey proof (TESTNET.md) | Bounds |
|---|---|---|---|---|
| CAP-0087 ML-DSA host functions | `propose_upgrade` needs the named admin's authorisation **and** an ML-DSA-44 signature verified by `env.crypto().ml_dsa_44_verify` against the 1312-byte key fixed at `init`. FIPS 204 context `karatbid-upgrade-v1`; message binds this contract's strkey, the 32 wasm-hash bytes and a monotonic nonce (`upgrade_message`, `upgrade_nonce`). Each accepted proposal consumes the nonce. Off-chain half: `tools/upgrade-signer` (RustCrypto `ml-dsa`, the crate soroban-sdk 30 tests with; seed file path named by the caller, never in the repo) | Tests: good signature proposes; wrong hash, corrupted, wrong key, wrong contract, signature-without-admin and replay-after-cancel all fail; failed proposals consume no nonce; contract and signer message bytes match. Real-WASM upgrade/migration proofs propose through this same gate | Init with a generated key; signed proposal fc0b0237973261394206c45b6d9bef210d1f76c6e1f06267ab381a489d6793c8 (nonce 0 to 1, fee 205,041 stroops testnet XLM, ML-DSA cost inside it, not isolated), cancel fef0f15abc3aa9e6c90a113d512f5c6e86bbe662ec408728c711bfe91be39c37, never executed; corrupted and replayed signatures refused in live-state simulations | ML-DSA-44 is category 2, the smallest set. Network signatures stay Ed25519: this hardens upgrade control, not accounts or funds. No key rotation function exists, so a lost seed prevents fresh signing, though an already pending approved proposal can survive until cancelled or replaced. A bad signature traps in the host function, by design, not an error code |
| CAP-0084 muxed contract (W) addresses | `create_lot_with_payout` lets the seller name any `MuxedAddress`; the shipped shape is one seller-owned `contracts/payout-account` with a seller-chosen 64-bit id (concurrent lots can shift a guessed lot id). The lot stores plain address + id + full strkey (a W cannot own data or sit in a data key); settlement rebuilds the exact destination, transfers to it, and checks the exact balance gain on the underlying address. KaratBid itself is refused as payout | Tests: W payout settles exact net to the payout contract, the token transfer event carries id 424242, seller/KaratBid balances stay 0, owner-only withdraw; plain seller default; short transfer to a W payout fails whole; `scripts/muxed-w.py` strkey checked against the SDK parser | Payout account CBQQZ6VZZTMEXMFKZR2YUYBJRZ6I275455YTAMZPWDYZW462JODZMGOP deployed; lot 1 settled f646b05883c4cdd63322e0c65eb7f27e23ae83d59dd85cad70202f7d0e40e096 to its W address with id 1; the RPC transfer event carries to_muxed_id 1, Horizon effects carried no muxed id; owner withdraw followed | The id is attribution in the transfer event, not an enforced sub-balance: funds pool in the seller's account and only its owner moves them. No escrow or custody by KaratBid. A buyer equal to the payout is refused, since no exact gain could show |
| CAP-0088 millisecond ledger close times | The contract still reads whole seconds (that is all a transaction sees). `scripts/ledger-ms-audit.py` takes journey transaction hashes or ledgers, decodes `closeTimeMs` from Horizon's `header_xdr` (Horizon itself exposes no millisecond field — checked live 2026-12-16), verifies `closeTime == closeTimeMs // 1000` and the header sequence, and prints ledger order, millisecond gaps and same-whole-second ledgers | Self-test (synthetic signedMs header, mismatch refused) plus a live read-only run 2026-12-16: testnet ledgers 6285952–6285954, protocol 30, arm 3, close_ms …358, 5000 ms gaps. That proves the reader on public testnet, not any KaratBid transaction | Run over all 27 journey hashes: all protocol 30, arm 3, close-time and sequence verified, no same-whole-second pair; table in TESTNET.md | Milliseconds order ledgers, never transactions inside one ledger. Cadence is still about 5 seconds; no faster-ledger or sub-second claim |

## Same-whole-second review (CAP-0088)

Consecutive ledgers may now report the same whole-second timestamp.
Nothing in KaratBid assumes the timestamp strictly increases: lot and
offer expiry compare `now >= expires_at`, an offer must expire strictly
after `now`, feed age and future-skew are second bounds, and the upgrade
delay is an eta comparison — a repeated second changes none of their
meanings, it only means two ledgers can sit on the same side of a bound.
Storage life is the real sensitivity: TTL is in ledgers (400,000), so a
14-day lot is covered down to about 3.02 seconds per ledger if nobody
touches it (every write re-extends). At today's ~5 seconds and SDF's
stated 3.5-second target that holds; a cadence below ~3 seconds would
need the TTL constants raised before maximum-length lots were safe.

## Older, Protocol 30, unproven

- **Older, not Bell:** SEP-40 oracle reads, the Stellar Asset Contract
  settlement transfer, the one-day delayed upgrade with cancel, muxed M
  accounts, and address credentials (CAP-71-02, Protocol 27 — a
  client/CLI concern, no contract code here).
- **Protocol 30:** the three rows above, on soroban-sdk 30.0.0.
- **Proved on testnet 2026-12-16 (TESTNET.md):** the full controlled
  journey, a W id in the live RPC transfer event (Horizon effects carried
  no muxed id), an ML-DSA proposal and cancel (verification cost inside
  the 205,041-stroop fee, not isolated), and the millisecond audit.
- **Still unproven:** any mainnet KaratBid transaction, an executed
  upgrade, a plain-seller lot on a chain (tests only), users, volume,
  and every bound in README.
