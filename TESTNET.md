# Testnet journey — run and read back, 2026-12-16

Stellar testnet only (protocol 30, passphrase "Test SDF Network ;
September 2015"), 2026-12-16T20:59:54-21:06:57Z, $0, fresh controlled
accounts funded by Friendbot, a labelled mock oracle and a labelled
`TESTDOLLAR`. Every contract invoke was simulated before sending;
deploys used `--optimize=false`, so on-chain WASM hashes equal the
hashes below. No mainnet write, no users, no volume. PROOF.md indexes three named journeys and their principal identifiers. The manifests contain the transaction lists. The duplicate-settle check was a simulation outside the 27 included transactions. This first account is run 1, the original controlled capture;
run 2 is the controlled client repeat and run 3 the controlled
safety-client repeat, each with its own raw manifest, and no receipt
from one is ever attached to another. The December 16 event record
lists video as optional; none was made.

## Contracts and accounts

- KaratBid `CB2UDVFQBCGRDZFCM2MRYEGOHLRGEYQYRD6BVBON46X4MLIFUYR2AB2U` — WASM 28,488 bytes, `9351e4b05307d1d57e187a0fed8cfa3df00c9fe88870f0df662993a07044462a`
- Controlled mock oracle, labelled, `is_mock()` = true, 8 decimals, USD:
  `CDTF3I5MR4OJ2G5NS3SNNP245BQ2GAA3R3T34HH6B7L2A2WWPEO7DGBQ` — WASM 3,533 bytes, `272b115c110f70abfed70b1f2b994b8386dd89f27663b04c56dfcfa259e8a65f`
- Seller payout account (owner = seller, read back):
  `CBQQZ6VZZTMEXMFKZR2YUYBJRZ6I275455YTAMZPWDYZW462JODZMGOP` — WASM 1,712 bytes, `4944d0e6b39a97d6ddbbbfc4484026509e8d6688b55ff117b319d015c6a28fd5`
- TESTDOLLAR Stellar Asset Contract (7 decimals, symbol TESTDOLLAR,
  issuer = admin; a test dollar, not USDT0): `CBETAZYU7KZNN5IPOYSL3XUSVRZJBWUG2MMFQT7OEV6ZJLUHQF7NQBBY`
- Muxed W payout for lot 1: `WBQQZ6VZZTMEXMFKZR2YUYBJRZ6I275455YTAMZPWDYZW462JODZMAAAAAAAAAAAAGVEW`
- Controlled accounts: admin/issuer `GCRCDY6IN6M2KFCBSQ5ZKWHN3HEPB4O32XXAX27RGETXP3QAYVEFMK26`,
  seller `GC3MEKNPCSB5LGAUTIE4WHCGWYTFBFDJCHE5WJE5VQEPUYDFQFTTQ4QP`,
  refiner A `GDYURIZVM5F3XL4DPQIWDUBXOFII4QIDY3NOXUCFXA4SU5AGFYGSR55Z`,
  refiner B `GCIC57YRDWHIQ5MELU2LMPMETYIVXED6JXFPKL32SE22UNPAY65KPLYU`
- Reference-token config value `CC2RBGYNCFBCVENIDL5BFBWPH4OUZM2UA3OD2K2N54GLMWCC4KWPVAGO` is the mainnet XAUM
  contract strkey used only as the mock oracle's asset identifier on
  testnet. No testnet XAUM token is claimed and nothing calls it. The
  mock was seeded with a dated mainnet read, raw 367369500000
  (3673.695 USD per XAUM token, 8 decimals), timestamp 1797451430 =
  2026-12-16T20:03:50Z, true timestamp kept — a labelled mock, not a
  live feed. The reference is per XAUM token, never spot melt. Age at
  lot creation 3,524 seconds, inside `max_age_secs` 43200. That is the
  one dated price observation this lot used; the 2026-12-14 base and
  scale check in README.md (USD, 8 decimals, 3677.605 at that read) is
  a separate observation, never the lot price. The mock cannot
  authenticate its seed.

## What happened

KaratBid was initialised with the admin, mock, XAUM identifier,
TESTDOLLAR, 43200 and a fresh ML-DSA-44 verifying key (config read-back
matched the generated key). Lot 1 came first, with the W payout, id 1:
18k, 100000 mg, duration 86400, created_at 1797454954
(2026-12-16T21:02:34Z), expires_at 1797541354 (2026-12-17T21:02:34Z),
snapshot 367369500000 at 1797451430, reference 88584027686
(8,858.4027686 TESTDOLLAR). `get_lot` read back the payout contract,
payout_id 1 and the exact W strkey.

The headline flip, batch 0, offer expiry = lot expiry:

- Offer 1 (A): 9500 bps, refining 5000000000, handling/assay 0,
  net 79154826301 (7,915.4826301)
- Offer 2 (B): 9200 bps, refining 500000000, handling/assay 0,
  net 80997305471 (8,099.7305471)

`best_offer(1,0)` = 2 — the lower headline wins on net. Exactly
80997305471 seven-decimal units (8,099.7305471 TESTDOLLAR) were minted to B (trustlines first), offer 2 was
accepted, and settlement moved funds buyer to the seller-designated W
payout — that is all "direct" means here — with the
seller as source and a buyer Soroban authorisation entry covering the
settle and the asset transfer to the exact W. Settle
`f646b05883c4cdd63322e0c65eb7f27e23ae83d59dd85cad70202f7d0e40e096` succeeded at ledger 6286291 and returned 80997305471.
The RPC transfer event from the asset contract carries amount i128
80997305471 and **to_muxed_id u64 1**. Horizon effects
`0026999414258167809-0000000001` (account_debited, B, 8099.7305471
TESTDOLLAR) and `0026999414258167809-0000000002` (contract_credited,
payout contract, 8099.7305471 TESTDOLLAR) are the saved credit and debit. In each saved settlement the Horizon contract credit contains `contract_muxed` and `contract_muxed_id` equal to the W address and string '1' respectively. The RPC transfer event carries numeric `to_muxed_id` 1. Its recipient topic is the underlying payout contract. The ID attributes the transfer and creates no separate balance. Balances after settlement: B 0, seller 0,
payout 80997305471, KaratBid 0. The owner then withdrew 80997305471
from the payout account to the seller. Final: seller 80997305471, A 0,
B 0, payout 0, KaratBid 0 (an admin asset "balance" read is the issuer
max-i64 convention, not holdings). Batch Sold (a lot has no Sold status), offer 2 Settled,
best_offer after sold = 0.

The checks in this paragraph were simulations against live testnet state,
**not included transactions** (Failure categories are kept apart: an included transaction, a rejected submission, a local stop, and a refused simulation are different outcomes. The duplicate-settle checks were simulations; contract error #28 is an error number, not an included extra transaction.): duplicate settle of offer 2 gave `Error(Contract, #28)`
OfferNotAccepted; an attempt to accept the other offer (offer 1) after sale gave `Error(Contract, #19)`
BatchNotOpen; a corrupted ML-DSA signature gave
`Error(Crypto, InvalidInput)` with the nonce still 0; replay of the
consumed signature after cancel gave `Error(Crypto, InvalidInput)` with
the nonce still 1.

CAP-0087 live: upgrade_nonce 0, the upgrade message for the deployed
hash read back, signed with `tools/upgrade-signer`, admin
`propose_upgrade` succeeded
(`fc0b0237973261394206c45b6d9bef210d1f76c6e1f06267ab381a489d6793c8`),
eta 1797541554 (2026-12-17T21:05:54Z), pending upgrade = that eta and
the deployed WASM hash, nonce 1, then `cancel_upgrade` succeeded
(`fef0f15abc3aa9e6c90a113d512f5c6e86bbe662ec408728c711bfe91be39c37`)
and pending read back null. **The upgrade was never executed.** The
proposal fee charged was 205,041 stroops of testnet XLM, with the live
ML-DSA verification cost inside it, not isolated.

A failure kept plainly: the first settle envelope
`a5b17ef60f747cfde9024f52b71068ce2e3e0c1618a1c3af8a8f15ce08ab818c` was
rejected at submission with `TxBadAuthExtra` (known outcome, not
included, balances and state read back unchanged) because the CLI left
the buyer Soroban authorisation entry void. The cure was authorising
that entry with the Stellar SDK and keeping only the seller envelope
signature; that is the successful settle above.

## Transactions (all Horizon-verified successful; fee = stroops of testnet XLM)

- friendbot-admin 65e8fe3cb3c549e31e78265a4cf4ace4f3f194b5d0e47f5b3cf11abc3eb52dbd ledger 6286228 2026-12-16T20:59:54Z
- friendbot-seller 98c909a8cd3befac47cbaab756acdff5b4ef118c317f6b53cf93b333e138a464 6286229 20:59:59Z
- friendbot-refiner-a de779dc3760130875eabe1d7bf1aa42721779bb6e18a53e946dc9843d90d7619 6286230 21:00:04Z
- friendbot-refiner-b 7e35a91858f510152499ea9ea9fec88e283b8b49c36293376cb8b6f06064e5b9 6286231 21:00:09Z
- mock-wasm-upload fbaec40ddd9b68a7dec9bd42848290699a758b6deb2dd18bc7d1ba6e7e8134b7 6286235 21:00:29Z fee 15955499
- mock-deploy 8db1e71b3e8a0a5b3239563102cb3e7a2d94046836ae211e8243a37ffe560369 6286236 21:00:34Z fee 52845
- testdollar-sac-deploy fb40947e8e4a2d74ff545bbecdc86d1f94da7ed6fe660490ed8b307d9089ae99 6286239 21:00:49Z fee 233724
- payout-wasm-upload ac81451b38588955a2d04e43d9a28c73e95ab45f390320cc2f8175db2e4bfffd 6286241 21:00:59Z fee 9432814
- payout-deploy e335cbad151340d4eeb97e25cf5b0ef9a15f8c408f49085e7a4e837fef628c1d 6286242 21:01:04Z fee 52811
- karatbid-wasm-upload ce569bc835b547edebaad523d76e10801a05bb7f7167eb57bebe742c55f1ff01 6286243 21:01:09Z fee 92535069
- karatbid-deploy 44b1de9d150da496f7c581ca1a10bc8557db9d4b617c835eb159bde391b62204 6286244 21:01:14Z fee 52948
- mock-init e9a39df4012c1c66ee37a616020c5de470dd8e7cf19e84a13bfee2f977e91506 6286248 21:01:34Z fee 73741
- mock-set-price e9320aaedd6d22c576e8cded0808290b39a063833426e695e2d1fdf00fcc269d 6286249 21:01:39Z fee 53244
- payout-init c90860526f6ba453fd7b345414e8f0ca3f6456be577f2b2c284bd18021ac2b2a 6286250 21:01:44Z fee 21973183
- karatbid-init 9664ce9058df7d6c059d8666b9b27810d6628231617b88aac288f44c336df98b 6286252 21:01:54Z fee 216143524
- trust-seller e9f6654facb1549382b40b3c89ed8c423e44fab225fc88b9e009d81681de917f 6286255 21:02:09Z fee 100
- trust-refiner-a a897ed81d614f60e1fb33fc8fe8269cb0a6d5b6b95c706e4b2b11a3167f5d060 6286256 21:02:14Z fee 100
- trust-refiner-b 457b9af0f91cccd754753a4e261f44f147074a6beeb0f460ad110067189ba943 6286257 21:02:19Z fee 100
- create-lot-w 67e20650bf56f74bf3019e666ef518c33ff16d8bf1b23e289255a79e0d1986b2 6286260 21:02:34Z fee 1146811
- offer-a 31ef3a9d46a8a52bc32bfb5ce76c29fdcb9b44ebea93e59833c1674a2958cc9a 6286264 21:02:54Z fee 922392
- offer-b 3a2570a2e507616a00a48c38843174028f1acb91d498808bd5a349724971c2c0 6286266 21:03:04Z fee 737528
- mint-testdollar-b 5292bd00816ca0712bc4476d58204a8b73a3666d378fb86f9576138415fc9d21 6286269 21:03:19Z fee 4614
- accept e9baadfaaf5acf96ee42efde0ccc4c2866abd8616fa6dceaa2495ab7a5c84ced 6286270 21:03:24Z fee 17770
- settle f646b05883c4cdd63322e0c65eb7f27e23ae83d59dd85cad70202f7d0e40e096 6286291 21:05:09Z fee 461756
- withdraw a1e5f255b7cb4de457ce52bc7d6233c010a054fdeee30126e848417e6e84e56f 6286296 21:05:34Z fee 6820
- propose-upgrade-ml-dsa fc0b0237973261394206c45b6d9bef210d1f76c6e1f06267ab381a489d6793c8 6286300 21:05:54Z fee 205041
- cancel-upgrade fef0f15abc3aa9e6c90a113d512f5c6e86bbe662ec408728c711bfe91be39c37 6286302 21:06:04Z fee 3906

## CAP-0088 millisecond audit

`scripts/ledger-ms-audit.py` over all 27 hashes. All protocol 30, arm 3
(signedMs), `closeTime == closeTimeMs//1000` and the header sequence
verified by the script; no same-whole-second pair. Bound: milliseconds
order ledgers, never transactions inside one ledger.

```text
ledger=6286228 close_ms=1797454794365 tx=65e8fe3c… (friendbot-admin)
ledger=6286229 close_ms=1797454799365 gap_ms=5000
ledger=6286230 close_ms=1797454804365 gap_ms=5000
ledger=6286231 close_ms=1797454809365 gap_ms=5000
ledger=6286235 close_ms=1797454829365 gap_ms=20000
ledger=6286236 close_ms=1797454834365 gap_ms=5000
ledger=6286239 close_ms=1797454849365 gap_ms=15000
ledger=6286241 close_ms=1797454859365 gap_ms=10000
ledger=6286242 close_ms=1797454864365 gap_ms=5000
ledger=6286243 close_ms=1797454869365 gap_ms=5000
ledger=6286244 close_ms=1797454874365 gap_ms=5000
ledger=6286248 close_ms=1797454894365 gap_ms=20000
ledger=6286249 close_ms=1797454899365 gap_ms=5000
ledger=6286250 close_ms=1797454904365 gap_ms=5000
ledger=6286252 close_ms=1797454914365 gap_ms=10000
ledger=6286255 close_ms=1797454929365 gap_ms=15000
ledger=6286256 close_ms=1797454934365 gap_ms=5000
ledger=6286257 close_ms=1797454939365 gap_ms=5000
ledger=6286260 close_ms=1797454954365 gap_ms=15000 (create-lot-w)
ledger=6286264 close_ms=1797454974365 gap_ms=20000
ledger=6286266 close_ms=1797454984365 gap_ms=10000
ledger=6286269 close_ms=1797454999365 gap_ms=15000
ledger=6286270 close_ms=1797455004365 gap_ms=5000
ledger=6286291 close_ms=1797455109365 gap_ms=105000 (settle)
ledger=6286296 close_ms=1797455134365 gap_ms=25000
ledger=6286300 close_ms=1797455154365 gap_ms=20000 (propose ML-DSA)
ledger=6286302 close_ms=1797455164365 gap_ms=10000 (cancel)
```

Costs: the 23 fee rows listed above sum to 360066340 stroops of testnet
XLM; Horizon fees for all 27 transactions, including four Friendbot
fundings at 100 each, total 360066740. KaratBid init was 216143524 (the
1312-byte key and storage rent), WASM upload 92535069, lot 1146811,
offers 922392 and 737528, accept 17770, settle 461756, withdraw 6820;
that ongoing lot/offers/accept/settle/withdraw subtotal is 3293077,
excluding deployment, init, trustlines, mint, upgrade proposal/cancel,
re-seeds and TTL extension. Testnet figures, not a mainnet price claim.

The demo is dated. Equality passes at 2026-12-17T08:03:50Z (age exactly
43200); the earliest stale whole second is 2026-12-17T08:03:51Z, subject
to ledger close. No re-seed is claimed here. Actual storage lifetimes
read at ledger 6286941, collected 2026-12-16T21:59:23Z: KaratBid instance
and code until 6686252; labelled mock instance 6407195 and code 6407194;
payout instance and code 6686250; TESTDOLLAR instance 6407198; lot 1
6686260; offers 6686264 and 6686266; batch offers 6686264. At five-second
ledgers the mock and TESTDOLLAR lifetimes end around 2026-12-23T21:00Z,
earlier at faster cadence, well before KaratBid. Restoration may be
needed if entries archive; the keeper script does not promise it.
Captured public proof is in `evidence/2026-12-16/manifest.json`, checked
offline by `scripts/verify-journey.py` and replayed by `scripts/replay.py`.

## Bounds

Testnet only; controlled accounts; a labelled mock price from a dated
mainnet read, not a live feed; TESTDOLLAR is a test dollar, not USDT0,
and has no value; refusal checks are live-state simulations, not
included transactions; the upgrade was proposed and cancelled, never
executed; the W id is attribution in the transfer event, with funds
pooled in the seller payout account; In each saved settlement the Horizon contract credit contains `contract_muxed` and `contract_muxed_id` equal to the W address and string '1' respectively. The RPC transfer event carries numeric `to_muxed_id` 1. Its recipient topic is the underlying payout contract. The ID attributes the transfer and creates no separate balance. the optional plain-seller second lot was not
run (the W lot plus withdraw covers the payout path; the plain default
is covered in tests). No users, volume, escrow or custody by KaratBid,
assay, insurance, shipping, or commercial compliance is claimed. The
reference is the USD price of one XAUM token, never spot melt.

## Client-script run, 2026-12-16

`client/journey.py` itself completed one fresh controlled testnet journey
2026-12-16T22:31:29-22:33:44Z, 27 transactions, same dated labelled-mock
price 367369500000 @1797451430, TESTDOLLAR only, no mainnet write.
KaratBid `CAQ3BIKZ5QO4O5MRCO4XW5ME56T2T6G4WEMY7SYOYA2P5RWIAORJHCAA`,
mock `CCUIXL2DVPZBDKNIKO2GDVJYPAP6ZSIYHQ6IKAXK2T23YXA56YP6UVSM`,
payout `CAC6ULJZLCIFKVEWJC4GXPODFVYWJ6KTR5BRXELZ2NLGLBZXYT2563PM`,
TESTDOLLAR `CCZWUEKRU5SYO5F4PRNS645QAU2F7YT2MALZFGYLF75F37E6U4ZOMXPO`.
Lot 1 reference 88584027686, best offer 2, net 80997305471, settle
`a39befd28090682fcc89eb1b26ecb640956716fe6262651fe92a2b0f842ea48a`
ledger 6287350, RPC to_muxed_id 1, final seller 80997305471 and payout,
KaratBid and buyer 0; ML-DSA proposal made and cancelled, never executed;
the duplicate-settle check was a simulation outside the 27 included
transactions. Public records:
`evidence/2026-12-16/client-manifest.json` (259,105 bytes, SHA-256
`08657d3e3053694e0994cb5f4960a77a2fdd5ad84571ddd2103f3f593c7ac527`,
collected read-only 2026-12-16T23:04:20Z; raw receipts for all 27
transactions) beside the earlier client summary
`evidence/2026-12-16/client-journey.json` (the price and timestamp
above are recorded here, not in that summary). Run 1's event and receipts belong to run 1 alone. The
client as it stood that day ran this; a later change to client
behaviour needs a fresh demonstration.

Failed attempts kept honest: Friendbot 403 on a bare urllib user-agent;
asset deploy txMALFORMED before SDK prepare; CLI 30.0.1 --build-only
refusing --wasm-hash; one run cut by an operator time bound after accept
had landed (read back on chain, left incomplete; superseded only for
completion by the complete client run above, with its outcome and
cause kept here). Each fix is in the script with its measured reason.
No successful keeper execution was evidenced at that point (the later pass is below): a 2026-12-16 review found
its WASM-hash selection did not match the client record's keys; the
mapping is now explicit and fail-closed with self-tests, but no
successful keeper run followed then, so no
availability, extension or restoration claim rests on the keeper, and
the hand-run demo's other key shape is refused plainly, never
converted. Quoted net after three stated deductions is the exact
phrase throughout; the controlled difference is never a customer
saving.

## Client-safety run and keeper pass, 2026-12-16

The client then gained the safety shape its docstring names: pinned
testnet passphrase, RPC, Horizon and Friendbot with protocol 30 read
from RPC and Horizon; pinned XAUM identifier, release WASM sizes and
digests, CLI 30.0.1 and prerequisites validated in a read-only
preflight before any key or Friendbot call, with dry run reporting the
actual preflight separately from the plan; a dated, inspectable source
record (`scripts/live-reference.sh`, unsigned simulation only, strict
integers, unique CLI-printer fallback) re-validated against ledger time
with setup time kept, never re-dated; both nets recomputed before
funding, a tie or flipped order stopping the run explained; a new empty
private directory outside the tree, 0700/0600, unrelated paths refused
untouched; each contract uploaded, deployed and initialised
consecutively with the whole config read back; built envelopes checked
before signing for source, single operation, contract, function, exact
arguments, authorisation tree including the nested TESTDOLLAR transfer,
asset, destination, amount and fee bound; an incremental private journal
with the expected hash before each send and the outcome after, uncertain
sends reconciled by exact hash and never blindly retried, partial records
preserved; committed ids and results read from metadata and state;
balances before mint, after settlement and after withdrawal; the exact
settle event, Sold/Settled, duplicate settle required to be
`Error(Contract, #28)`; ML-DSA message, nonce, hash and one-day ETA
checked, cancel read back empty with the nonce unchanged. Source-record validation at run 3, stated exactly: it validated selected
identifiers, numeric bounds and ledger-relative price age, with raw CLI
output retained. Later local hardening re-runs the producer parser on the
retained raw output and compares every derived value (local self-tests only;
changed client behaviour was not demonstrated by run 3). Consistency
of a saved read is not authentication of a mock seed. Named limits:
Friendbot chooses its own transaction, so its hash comes from its
response; CLI-built Soroban resource data is fee-bounded, not re-derived
field by field; v1 init is still a separate call, minimised and verified,
not removed. Because behaviour changed, the client was demonstrated
again, and the attempts stay on the record:

- First safety attempt, price 368745400000 @1797462100, KaratBid
  `CDWUUKXEXQQFIZDU6XPFQJDELHUR2X6LOH6JWG7SASL3R7BCTQRHLETV`, settle
  `7e84bf19dda6e5e35d9075160774612df827c23a72f47cdb459aa2be64a6bc3f`
  ledger 6287967: 25 transactions, then stopped by its own new event
  check, whose first form expected the W strkey as the receiver topic.
  The measured shape is the underlying payout contract in the topic and
  the W id in the value; chain state was correct, the partial record
  stands as partial, and no proposal was made in that run.
- Second attempt completed 27 transactions (KaratBid
  `CDJUB4WA53L7SN5QTZK45IS56VI3XXSN27Q6QTREQ65YJYEYILX3ZXJU`, settle
  `d1315fb1035029bef6cd1ba8e2b25b5b1b6f8a293fd7e45e92ceb9a0d8106b3e`
  ledger 6288001), and its keeper pass then stopped at the first TTL
  extension: CLI `--build-only` left the extension unprepared at a
  100-stroop fee and submission refused it, known outcome, nothing
  included. The shared submit path now prepares extension and restore
  operations too, so the client was demonstrated once more rather than
  carried on the earlier bytes.

The demonstrated run of the shipped client: 2026-12-16T23:30:03-23:33:20Z,
$0, fresh controlled accounts, fresh dated source record read
2026-12-16T23:30:03Z, price 370129300000 (3701.293 USD per XAUM token,
8 decimals) @1797463480, labelled mock, TESTDOLLAR only, no mainnet
write, 27 transactions. KaratBid
`CDZZFTUBIEQAOATSHEA3576RNFWYIHM5F5U756JVFQWRFJIOUY6PXSPW`, mock
`CCLUWDJCANHZOQ6NIL4VNBOAVZBQW3ES2NW6EQVSGHJBSG4Z4EOWHKZR`, payout
`CDZGYQTQJZPQSPFYMEZIECJSJRXUFMRSJB7M2DZCJFXIVUTWM62W3K6H`, TESTDOLLAR
`CCPUNXQM26RJGVR2CTX5WUSIYHB53OL3YB2Q56VW2UNSAYPRM65343KH`, W
`WDZGYQTQJZPQSPFYMEZIECJSJRXUFMRSJB7M2DZCJFXIVUTWM62W2AAAAAAAAAAAAHT4O`.
Reference 89249499914, nets A 79787024918 and B 81609539920, committed
lot 1 and offers 1 and 2, best 2, settle
`b18c3c52c79e916118341d558bf9b3f3c33ab5443a74eb259eaba148486f0b0f`
ledger 6288063, exact event topics transfer, buyer B, underlying payout,
TESTDOLLAR issuer, value amount 81609539920 and to_muxed_id 1; balances
all zero before mint, payout 81609539920 and the rest zero after
settlement, seller 81609539920 and the rest zero after withdrawal;
duplicate settle `Error(Contract, #28)` in live-state simulation;
ML-DSA proposal eta 1797550384 (ledger close plus 86400), nonce 0 to 1,
cancelled, pending empty, nonce still 1, never executed. Public record:
`evidence/2026-12-16/client-safety-journey.json` (15,172 bytes, SHA-256
`f59e05d8edcf922f0dad2ff12eaeb8075e5bb6372b71523c3a6011a181a6992d`),
the journey record with its source record, hashes, read-backs and
millisecond audit. Raw receipts were collected afterwards, read-only
from public testnet RPC and Horizon only on 2026-12-17T00:16:20Z
(unsigned simulated contract reads included; no key, no chain write,
no mainnet read — the dated price is carried from the journey record
above and checked against the signed mock seed):
`evidence/2026-12-16/client-safety-manifest.json` (259,490 bytes,
SHA-256 `928686d46a0ef06b532994c9c82dd389d9e102dc413d867a30a8f06e46a8d91b`),
raw envelopes, results, metadata, ledger headers, the settlement
event, effects, state reads, balances and lifetimes for all 27
journey transactions, in run 2's manifest shape.
`scripts/verify-journey.py` now names this run and its own dated
price and verifies it offline on the same terms as runs 1 and 2
(strict XDR, recomputed hashes, source and authorisation signatures,
nets derived from signed arguments, unique W event, effects, reads
and balances bound together; 35 mutations refused for this run; TransactionMeta
v4 and ML-DSA limits as in its docstring), and a read-only live
re-check the same hour compared 27/27 transactions with public
testnet reads, which proves no availability now. Exact bounds: the
keeper transactions below are not in the manifest; a separate
read-only capture (evidence/2026-12-16/keeper-receipts-captured-2026-12-17.json,
SHA-256 d405ec76a24e098295791ae1cb2e3898922c0555d0f6f6704888cecbc691d6e7)
holds all 12 retained keeper receipts, verified offline by
scripts/verify-keeper.py, not a consensus inclusion proof; the manifest reads and lifetimes
are as of collection, after that pass, so its lifetimes carry the
keeper extensions and its live reference is the re-seeded same dated
reading, not the journey's own closing state; the pending proposal
and the duplicate-settle simulation refusal are carried from the
journey record, not re-observed; replay supports all three runs, each
from its own manifest.

One successful keeper pass followed on that same directory,
2026-12-16T23:33:38-23:34:45Z, from a fresh dated source record (same
oracle reading, 370129300000 @1797463480, read 2026-12-16T23:33:38Z,
never re-dated): exactly the matching settle event verified and
preserved, lifetimes read before and after, 11 entries extended to
400000 ledgers (four instances, three code entries, lot, batch list,
both offers; ledgers 6288074-6288084), the payout TESTDOLLAR balance
entry already 518390 ledgers out and left alone, the KaratBid balance
entry absent because KaratBid never held funds and recorded as absent,
mock re-seeded `bff9c67df77244f42bcfc8e6ad78757b9788658a6ef36c9a7be2922b0dbafb25`
ledger 6288085, lot, offers, config, owner, pending, nonce, balances and
live reference read back. Mock instance lifetime 6408997 to 6688075 and
TESTDOLLAR instance 6408995 to 6688077 are the entries that mattered.
Record: `evidence/2026-12-16/keeper-pass.json` (7,988 bytes, SHA-256
`6bb0becd62b5a08185bb4d85d003eab2071c3cc1a77755685ecdd2c4bc363ecb`).
One dated pass, not an uptime promise; extension is not restoration,
and re-reading or re-seeding the same observation does not refresh its
timestamp. For new lots, the recorded price first exceeds the
43,200-second age bound at age 43,201 seconds. No users, pilot or demand follow from any of it.
