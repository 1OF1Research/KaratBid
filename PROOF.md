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
that clone proves nothing about a later revision. Build chronology, with scopes kept apart. An earlier clean build on 2026-12-16 covered 106 files and five evidence pins, with a fresh Cargo home, target and Python environment and an existing toolchain and CLI; it recorded 45 contract tests (42 + 2 + 1), 5 signer tests, 4 upgrade tests, 7 migration tests and three unchanged release pins. That is earlier build proof, not a full build of a later file set. A later local run of the workflow blocks covered the exact 109-file review baseline `92c6e1b6ffc04b3d60e5829640d531a482d01aeb`: three offline blocks passed; seven of eight build blocks passed, including four after a manual substitution; the exact pinned Stellar CLI install exited 101 because `pkg-config` could not find `dbus-1.pc`, and the remaining four blocks used an existing CLI 30.0.1. It did not exercise hosted checkout or setup steps. The workflow file ships inactive at `ci/github-actions.yml`, outside `.github/workflows/`; CI has never had a hosted run for this tree, and no hosted CI pass is claimed. A connector push that included the workflow path was refused, and a later relocated push without that path succeeded; a specific permission diagnosis was not proved, so none is claimed here. Any later file set needs its own clean build on its exact bytes.

## Check it offline first

Python 3.10+, standard library only, no keys and no network:

```
python3 scripts/verify-journey.py
python3 scripts/replay.py
```

Or `sh scripts/judge-check.sh`, which also checks the seven evidence
digests below, the verifier mutation self-test and three synthetic
script self-tests. The verifier covers all three runs; replay supports all three runs
(`--run original`, `--run client`, `--run client-safety`), each driven by
its own manifest. Run 3's later keeper pass keeps its original digest-pinned summary, and a separate read-only capture (`evidence/2026-12-16/keeper-receipts-captured-2026-12-17.json`, SHA-256 `d405ec76a24e098295791ae1cb2e3898922c0555d0f6f6704888cecbc691d6e7`, captured 2026-12-17T01:26:53Z) holds all 12 retained keeper receipts, verified offline by `scripts/verify-keeper.py` (11 exact footprint keys extended, one re-seed at the original timestamp, metadata before-state where v4 carries it; public reads are not a consensus inclusion proof, and this is not 93 trades). PROOF.md indexes three named journeys and their principal identifiers. The manifests contain the transaction lists. The duplicate-settle check was a simulation outside the 27 included transactions. Expected values:
27 transactions in each run. Runs 1 and 2: reference 88584027686
(8,858.4027686 TESTDOLLAR); offer A quoted net 79154826301
(7,915.4826301), offer B 80997305471 (8,099.7305471), B higher by
1842479170 (184.2479170) after the three stated deductions; W transfer
event `to_muxed_id` 1 for 80997305471; KaratBid balance 0. Run 3:
reference 89249499914, nets A 79787024918 and B 81609539920, W event
`to_muxed_id` 1 for 81609539920, KaratBid balance 0. A digest
identifies a copy; a digest alone cannot certify a network, and the
verifier prints the scope it actually checks. The verifier strictly decodes all three runs' envelopes, results and
headers, recomputes hashes, checks source and authorisation
signatures, derives the nets from signed arguments, and binds the
unique W event, effects, reads and balances together; 33 / 35 / 35 mutations
are refused across the three runs in its self-test. Limits, in its docstring:
TransactionMeta v4 is version-checked with events bound byte for
byte, not decoded field by field; the ML-DSA signature is not
re-verified offline (no standard-library ML-DSA); captured records
cannot certify network inclusion, current availability, ownership
or mock-seed provenance.

## Controlled runs, kept apart

Every run is a $0 Stellar testnet demonstration with fresh controlled
accounts, a labelled mock seeded from one reported dated read, and
valueless TESTDOLLAR issued by that run's admin. No users, pilot or
customer contact; the December 16 event record lists video as optional and none was made. In each saved settlement the Horizon contract credit contains `contract_muxed` and `contract_muxed_id` equal to the W address and string '1' respectively. The RPC transfer event carries numeric `to_muxed_id` 1. Its recipient topic is the underlying payout contract. The ID attributes the transfer and creates no separate balance. No USDT0, no house
wallet, no mainnet write. The mainnet XAUM identifier
`CC2RBGYNCFBCVENIDL5BFBWPH4OUZM2UA3OD2K2N54GLMWCC4KWPVAGO` is an input
label the mock answers for; nothing calls it. The reference is USD per
XAUM token, never spot melt, and the mock cannot authenticate its
seed. One dated price observation served each lot: runs 1 and 2 raw
367369500000 (3673.695 USD per XAUM token, 8 decimals) at 1797451430 =
2026-12-16T20:03:50Z; run 3 raw 370129300000 (3701.293) at 1797463480
= 2026-12-16T23:24:40Z. The separate 2026-12-14 base and scale check
(USD, 8 decimals, 3677.605 at that read) is a different observation,
never a lot price. The listed transactions document controlled
batches and zero market activity. No record here proves live
availability now.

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
  **No upgrade was executed on chain**, in any run.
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
  balances and lifetimes for all 27 included transactions. The duplicate-settle check was a simulation outside the 27
  included transactions. The earlier client summary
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
- The client as it stood at that hour ran this. Behaviour then changed,
  so the shipped client was demonstrated again, below.

### Run 3 — demonstrated shipped safety client, and one keeper pass

- Record: `evidence/2026-12-16/client-safety-journey.json` (15,172
  bytes), SHA-256
  `f59e05d8edcf922f0dad2ff12eaeb8075e5bb6372b71523c3a6011a181a6992d`:
  the journey record with its dated source record, 27 transaction
  hashes, read-backs and millisecond audit,
  2026-12-16T23:30:03-23:33:20Z. Raw receipts now stand beside it:
  `evidence/2026-12-16/client-safety-manifest.json` (259,490 bytes),
  SHA-256 `928686d46a0ef06b532994c9c82dd389d9e102dc413d867a30a8f06e46a8d91b`,
  collected read-only 2026-12-17T00:16:20Z from public testnet RPC
  and Horizon only (unsigned simulated contract reads included; no
  key, no chain write): raw envelopes, results, metadata, ledger
  headers, the settlement event, effects, state reads, balances and
  lifetimes for all 27 journey transactions, in the same shape as
  run 2's manifest, and `scripts/verify-journey.py` now names this
  run and its own dated price and verifies it offline on the same
  terms (35 mutations refused for this run; a read-only live re-check the same
  hour compared 27/27, which proves no availability now). Bounds:
  the keeper transactions below are not in this manifest (separate
  capture and scripts/verify-keeper.py above), and its reads and lifetimes are as of
  collection, after that keeper pass (11 extensions and a mock
  re-seed of the same dated reading), not the journey's own closing
  lifetimes; the pending proposal and the duplicate-settle simulation
  refusal are carried from the journey record, not re-observed. The safety shape itself — pinned testnet and
  identifiers, read-only preflight before any key, dated source record
  re-validated and never re-dated, intent checks before signing,
  journal with expected hash before each send, committed ids read from
  metadata, exact event and balances — is named with its limits in
  TESTNET.md and the client docstring.
- KaratBid `CDZZFTUBIEQAOATSHEA3576RNFWYIHM5F5U756JVFQWRFJIOUY6PXSPW`
- Labelled mock `CCLUWDJCANHZOQ6NIL4VNBOAVZBQW3ES2NW6EQVSGHJBSG4Z4EOWHKZR`
- Seller payout account
  `CDZGYQTQJZPQSPFYMEZIECJSJRXUFMRSJB7M2DZCJFXIVUTWM62W3K6H`, W payout
  `WDZGYQTQJZPQSPFYMEZIECJSJRXUFMRSJB7M2DZCJFXIVUTWM62W2AAAAAAAAAAAAHT4O`
- TESTDOLLAR `CCPUNXQM26RJGVR2CTX5WUSIYHB53OL3YB2Q56VW2UNSAYPRM65343KH`
- Reference 89249499914 (8,924.9499914 TESTDOLLAR); nets A 79787024918
  (7,978.7024918) and B 81609539920 (8,160.9539920), B higher by
  1822515002 (182.2515002) after the three stated deductions; committed
  lot 1, offers 1 and 2, best 2. Settle
  `b18c3c52c79e916118341d558bf9b3f3c33ab5443a74eb259eaba148486f0b0f`
  at ledger 6288063, exact event with `to_muxed_id` 1; balances zero
  before mint, payout 81609539920 and the rest zero after settlement,
  seller 81609539920 and the rest zero after withdrawal; duplicate
  settle `Error(Contract, #28)` in live-state simulation; ML-DSA
  proposal nonce 0 to 1, cancelled, pending empty, never executed.
- Keeper: `evidence/2026-12-16/keeper-pass.json` (7,988 bytes),
  SHA-256
  `6bb0becd62b5a08185bb4d85d003eab2071c3cc1a77755685ecdd2c4bc363ecb`.
  One successful pass on this same run,
  2026-12-16T23:33:38-23:34:45Z, from a fresh dated source record of
  the same reading, never re-dated: exactly the matching settle event
  verified, lifetimes read before and after, 11 entries extended to
  400000 ledgers (four instances, three code entries, lot, batch list,
  both offers; ledgers 6288074-6288084), one balance entry already
  further out and left alone, KaratBid's balance entry absent because
  it never held funds, mock re-seeded at ledger 6288085, state read
  back. One dated pass, not an uptime promise; extension is not
  restoration.

## Deployed WASM, every run

| WASM | Bytes | SHA-256 |
|---|---:|---|
| KaratBid | 28,488 | `9351e4b05307d1d57e187a0fed8cfa3df00c9fe88870f0df662993a07044462a` |
| Labelled mock | 3,533 | `272b115c110f70abfed70b1f2b994b8386dd89f27663b04c56dfcfa259e8a65f` |
| Seller payout | 1,712 | `4944d0e6b39a97d6ddbbbfc4484026509e8d6688b55ff117b319d015c6a28fd5` |

Runs 2 and 3's signed uploads, read from their envelopes by the
verifier, and run 3's pinned preflight digests are the same three
code hashes. Deploys used `--optimize=false`. A fresh build that produces a different size or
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
outcome and cause stay on the record. So do the safety attempts: a
first stopped by its own new event check after 25 transactions (chain
state correct, partial record partial, no proposal), and a second
complete 27-transaction run whose keeper pass then stopped at the
first TTL extension, known outcome, nothing included — after which
the shared submit path was repaired and the client demonstrated once
more as run 3 rather than carried on the earlier bytes.
Failure categories are kept apart: an included transaction, a rejected submission, a local stop, and a refused simulation are different outcomes. The duplicate-settle checks were simulations; contract error #28 is an error number, not an included extra transaction.

## Tests and the budget bound, measured 2026-12-16

`cargo test --locked` 45 (KaratBid 42, payout account 2, labelled
mock 1); upgrade signer 5; real-WASM upgrade proof 4; migration proof
7. Exact authorisation trees, one-event W binding, the classic M and
plain seller routes in tests, TTL threshold equality (PROTOCOL30.md)
and bound equality are in the contract suite. Budget. Seven was the largest default-budget real-WASM settlement batch demonstrated in this harness. Sizes 1, 2, 4 and 7 ran under the default. Sizes 8 and 16 were metered with limits removed. The reported SDK shadow-budget behavior does not establish a network limit. Best-offer lookup and the pruning walk on 64 entries also have default-budget tests. This loop does not show default failure at every size 8-16. Local host simulation with
mock-all authorisation: network signatures, footprint declaration and
transaction size are not modelled, and live limits are unmeasured.

A no-cost CI workflow file ships inactive at `ci/github-actions.yml`,
outside `.github/workflows/`. CI has never had a hosted run for this tree,
and no hosted CI pass is claimed. A connector push that included the
workflow path was refused, and a later relocated push without that path
succeeded; a specific permission diagnosis was not proved. The build
chronology and its two scopes are at the top of this file.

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
business. Runs 1 and 2's mock seed goes stale for new lots at the earliest whole
second 2026-12-17T08:03:51Z, run 3's reading at
2026-12-17T11:24:41Z, each subject to ledger close and no re-seed;
that does not invalidate a historical sale. Storage lifetimes and
retention are the network's — TESTNET.md gives the ledger numbers, one
keeper pass is not continuous uptime, and no restoration is promised. Local real-WASM
upgrade and migration proofs are local only; v1 has no migration
function and no on-chain upgrade is claimed.
