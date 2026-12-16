# Proof index — KaratBid

One page for a judge: what was run, where the record is, and what each
record can and cannot carry. TESTNET.md is the full account;
README.md, "Run it", is the route map.

**Revision.** This file cannot name the commit that contains it. The
exact revision is pinned at filing, in the submission fields, and every
claim here must be re-checked on that revision before it is relied on.
Historical commit, named for the record only:
`2ec177e3ebb0321c2fadcc3ca18307bb6bb8ff2c` (2026-12-16, 77 files; an
anonymous cold clone at that head ran the client self-test and the
offline verifier of that day). Work after it changes the commit, so
that clone proves nothing about a later revision, and no empty-cache
full build is claimed here.

## Check it offline first

Python 3.10+, standard library only, no keys and no network:

```
python3 scripts/verify-journey.py
python3 scripts/replay.py
```

Or `sh scripts/judge-check.sh`, which also checks the three evidence
digests below, the verifier mutation self-test and three synthetic
script self-tests. Expected values:
27 transactions in each capture; reference 88584027686
(8,858.4027686 TESTDOLLAR); offer A quoted net 79154826301
(7,915.4826301), offer B 80997305471 (8,099.7305471), B higher by
1842479170 (184.2479170) after the three stated deductions; W transfer
event `to_muxed_id` 1 for 80997305471; KaratBid balance 0. A digest
identifies a copy; a digest alone cannot certify a network, and the
verifier prints the scope it actually checks. The verifier strictly decodes both runs' envelopes, results and
headers, recomputes hashes, checks source and authorisation
signatures, derives the nets from signed arguments, and binds the
unique W event, effects, reads and balances together; 20 mutations
per run are refused in its self-test. Limits, in its docstring:
TransactionMeta v4 is version-checked with events bound byte for
byte, not decoded field by field; the ML-DSA signature is not
re-verified offline (no standard-library ML-DSA); captured records
cannot certify network inclusion, current availability, ownership
or mock-seed provenance.

## Two controlled runs, kept apart

Both are $0 Stellar testnet demonstrations with fresh controlled
accounts, a labelled mock seeded from one reported dated read, and
valueless TESTDOLLAR issued by that run's admin. No USDT0, no house
wallet, no mainnet write. The mainnet XAUM identifier
`CC2RBGYNCFBCVENIDL5BFBWPH4OUZM2UA3OD2K2N54GLMWCC4KWPVAGO` is an input
label the mock answers for; nothing calls it. The reference is USD per
XAUM token, never spot melt, and the mock cannot authenticate its
seed. One dated price observation served each lot: raw 367369500000
(3673.695 USD per XAUM token, 8 decimals) at 1797451430 =
2026-12-16T20:03:50Z. The separate 2026-12-14 base and scale check
(USD, 8 decimals, 3677.605 at that read) is a different observation,
never the lot price. Fifty-four listed transactions across two runs
document two controlled batches and zero market activity. Neither
record proves live availability now.

### Run 1 — original controlled capture

- Record: `evidence/2026-12-16/manifest.json`, collected
  2026-12-16T21:59:23Z, SHA-256
  `9564836a5b085464335877a16b516b138e7ebbc65d4a370d3872427bec520d15`.
  Raw envelopes, results, metadata, ledger headers, the settlement
  event, effects, state reads, balances and storage lifetimes.
- KaratBid `CB2UDVFQBCGRDZFCM2MRYEGOHLRGEYQYRD6BVBON46X4MLIFUYR2AB2U`
- Labelled mock, `is_mock()` true
  `CDTF3I5MR4OJ2G5NS3SNNP245BQ2GAA3R3T34HH6B7L2A2WWPEO7DGBQ`
- Seller payout account
  `CBQQZ6VZZTMEXMFKZR2YUYBJRZ6I275455YTAMZPWDYZW462JODZMGOP`, W payout
  `WBQQZ6VZZTMEXMFKZR2YUYBJRZ6I275455YTAMZPWDYZW462JODZMAAAAAAAAAAAAGVEW`
- TESTDOLLAR `CBETAZYU7KZNN5IPOYSL3XUSVRZJBWUG2MMFQT7OEV6ZJLUHQF7NQBBY`
- Settle `f646b05883c4cdd63322e0c65eb7f27e23ae83d59dd85cad70202f7d0e40e096`
  at ledger 6286291; owner withdrawal
  `a1e5f255b7cb4de457ce52bc7d6233c010a054fdeee30126e848417e6e84e56f`;
  ML-DSA proposal
  `fc0b0237973261394206c45b6d9bef210d1f76c6e1f06267ab381a489d6793c8`,
  cancel `fef0f15abc3aa9e6c90a113d512f5c6e86bbe662ec408728c711bfe91be39c37`.
  **No upgrade was executed on chain**, in either run.
- "Direct" means buyer to the seller-designated payout, in the same
  transaction that marks the batch Sold. The owner withdrawal to the
  seller is a separate transaction. Funds pool in the seller-owned
  payout contract; W id 1 carries attribution and is neither unique
  nor a sub-balance. The stored losing offer still reads Live and is
  ineligible; the sold batch cannot reopen.

### Run 2 — client-script repeat (raw receipts now preserved)

- Record: `evidence/2026-12-16/client-manifest.json` (259,105 bytes),
  SHA-256
  `08657d3e3053694e0994cb5f4960a77a2fdd5ad84571ddd2103f3f593c7ac527`,
  collected read-only 2026-12-16T23:04:20Z: raw envelopes, results,
  metadata, ledger headers, settlement event, effects, state reads,
  balances and lifetimes for all 27 included transactions. The named
  28th step, duplicate_settle, was refused in live-state simulation
  and is not an included transaction. The earlier client summary
  `evidence/2026-12-16/client-journey.json`, SHA-256
  `c3374678d3cc4f542ff9fc61ad596f9efed647de02fdb59fa33982859ce614f4`,
  stays beside it; its price and timestamp are in TESTNET.md. Never
  attach run 1's event or receipts to run 2's transactions. Both runs
  also re-checked live read-only 27/27 on 2026-12-16 (verifier
  `--live` scope and limits in its docstring); that dated read proves
  no availability now.
- KaratBid `CAQ3BIKZ5QO4O5MRCO4XW5ME56T2T6G4WEMY7SYOYA2P5RWIAORJHCAA`
- Labelled mock `CCUIXL2DVPZBDKNIKO2GDVJYPAP6ZSIYHQ6IKAXK2T23YXA56YP6UVSM`
- Seller payout account
  `CAC6ULJZLCIFKVEWJC4GXPODFVYWJ6KTR5BRXELZ2NLGLBZXYT2563PM`, W payout
  `WAC6ULJZLCIFKVEWJC4GXPODFVYWJ6KTR5BRXELZ2NLGLBZXYT256AAAAAAAAAAAAEIL2`
- TESTDOLLAR `CCZWUEKRU5SYO5F4PRNS645QAU2F7YT2MALZFGYLF75F37E6U4ZOMXPO`
- Settle `a39befd28090682fcc89eb1b26ecb640956716fe6262651fe92a2b0f842ea48a`
  at ledger 6287350; owner withdrawal
  `f934eb1ecb5f59759a3e944809a8562b1ab8df936e7aa6050affac783d668b35`;
  ML-DSA proposal
  `1d54a8d6fc4fd642cb5685bd629d94c82c5900c339213e71d548fec4d5b8195d`,
  cancel `0a3a9e1f5d521563e9a1bd141ff1819556fcb44b0d803c32a2a355696488081a`.
- The client as it stood on 2026-12-16 ran this. Any later change to
  client behaviour needs a fresh demonstration before anyone says the
  changed client ran.

## Deployed WASM, both runs

| WASM | Bytes | SHA-256 |
|---|---:|---|
| KaratBid | 28,488 | `9351e4b05307d1d57e187a0fed8cfa3df00c9fe88870f0df662993a07044462a` |
| Labelled mock | 3,533 | `272b115c110f70abfed70b1f2b994b8386dd89f27663b04c56dfcfa259e8a65f` |
| Seller payout | 1,712 | `4944d0e6b39a97d6ddbbbfc4484026509e8d6688b55ff117b319d015c6a28fd5` |

Run 2's signed uploads hash to the same three code hashes. Deploys used
`--optimize=false`. A fresh build that produces a different size or
hash is a different artifact: it needs its own proof, and these
records stay historical. Compare all three before trusting a rebuild;
a clean checkout alone does not prove the comparison.

## Failures, outside the success count

Preserved in TESTNET.md, with outcomes and causes: the first settle
envelope rejected at submission with `TxBadAuthExtra` (not included,
state read back unchanged); a Friendbot 403 on a bare user-agent; an
unprepared asset transaction; a CLI deploy incompatibility; and one
run stopped by an operator time bound after acceptance had landed.
That stopped run is superseded only for completion, by run 2 — its
outcome and cause stay on the record. Duplicate-settle and other
refusals were live-state simulations, not included transactions.

## Bounds

No users, pilot, demand, adoption, independent counterparties, assay,
shipping, insurance, physical delivery, guaranteed payment, escrow or
custody by KaratBid, mainnet economics, commercial compliance or
market saving is claimed. The 184.2479170 TESTDOLLAR difference is a
controlled quote comparison, never a customer saving; "quoted net
after three stated deductions" is the exact phrase, because fees,
assay differences, shipping or token restrictions outside those three
deductions can change what a seller receives. Ranking is advisory and
either party may decline. Testnet fee figures price no mainnet
business. The mock seed goes stale for new lots at the earliest whole
second 2026-12-17T08:03:51Z, subject to ledger close and no re-seed;
that does not invalidate a historical sale. Storage lifetimes and
retention are the network's — TESTNET.md gives the ledger numbers, and
no continuous uptime or restoration is promised. Local real-WASM
upgrade and migration proofs are local only; v1 has no migration
function and no on-chain upgrade is claimed.
