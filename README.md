# KaratBid

**KaratBid is a controlled Stellar testnet demonstration for Stellar Hacks Full Orbit. In this example, a seller chooses between two synthetic quotes and the buyer pays the seller-designated payout.**

The proposed setting is an independent jewelry workshop that accumulates
scrap gold in separate karat batches. A headline payout percentage can
mislead once refining, handling and assay deductions differ, so the
demonstration compares quoted net after three stated deductions on one
agreed batch and one dated snapshot. One KaratBid contract coordinates a
configured oracle, the settlement asset contract and an optional seller
payout account on Stellar. The oracle feed and the named upgrade admin are
still trusted inputs, named below. There is no proof yet that a workshop
can obtain two comparable quotes, wants the terms public, or wants this
payment rail; MARKET.md keeps that gap in front.

Dated component inventory, 2026-12-16. In this tree: the KaratBid contract,
a seller-owned payout account, a labelled test-only mock oracle, an
ML-DSA upgrade signer, a testnet client and demo keeper, offline proof and
replay scripts, a local calculator page, and local upgrade and migration
proofs. Dependencies and tools named in the tree include soroban-sdk
30.0.0, RustCrypto ml-dsa =0.1.2, the Python stellar-sdk 17.0.2 (with its
hashed transitive lock), Rust 1.100.0 with wasm32v1-none, Stellar CLI
30.0.1, Python and Node. Public interfaces and definitions credited below
include SEP-40, RedStone's SEP-40 feed and Matrixdock's XAUm definition.
This inventory is not a claim about creation history: public timestamps
alone cannot establish it, and prior work, any adapted examples, rights,
contributor roles and required author or tool disclosures are confirmed
privately against the actual rules, not asserted here.

## Check it first — offline, two commands, no keys

Python 3.10+, standard library only, no network and nothing signed:

```
python3 scripts/verify-journey.py
python3 scripts/replay.py
```

Expected values: 27 transactions in each run. Runs 1 and 2: reference
88584027686 (8,858.4027686 TESTDOLLAR); offer A quoted net 79154826301
(7,915.4826301), offer B 80997305471 (8,099.7305471), B higher by
1842479170 (184.2479170) after the three stated deductions; W transfer
event `to_muxed_id` 1 for 80997305471; KaratBid balance 0. Run 3:
reference 89249499914, nets A 79787024918 and B 81609539920, W event
`to_muxed_id` 1 for 81609539920, KaratBid balance 0. The matching
proof is [PROOF.md](PROOF.md). PROOF.md indexes three named journeys and their principal identifiers. The manifests contain the transaction lists. The duplicate-settle check was a simulation outside the 27 included transactions.
`sh scripts/judge-check.sh` adds the seven pinned evidence digests,
the verifier mutation self-test and three synthetic script self-tests.
The verifier covers all three runs; replay supports all three runs
(`--run original`, `--run client`, `--run client-safety`), each driven by
its own manifest. Run 3's later keeper pass keeps its original digest-pinned summary, and a separate read-only capture (`evidence/2026-12-16/keeper-receipts-captured-2026-12-17.json`, SHA-256 `d405ec76a24e098295791ae1cb2e3898922c0555d0f6f6704888cecbc691d6e7`, captured 2026-12-17T01:26:53Z) holds all 12 retained keeper receipts, verified offline by `scripts/verify-keeper.py` (11 exact footprint keys extended, one re-seed at the original timestamp, metadata before-state where v4 carries it; public reads are not a consensus inclusion proof, and this is not 93 trades).
A digest identifies a copy; it does not certify a network, build the
contracts, or prove availability now. The verifier strictly decodes all three runs' envelopes, results and
headers, recomputes hashes, checks source and authorisation
signatures, derives the nets from signed arguments, and binds the
unique W event, effects, reads and balances together; 33 / 35 / 35 mutations
are refused across the three runs in its self-test. Limits, in its docstring:
TransactionMeta v4 is version-checked with events bound byte for
byte, not decoded field by field; the ML-DSA signature is not
re-verified offline (no standard-library ML-DSA); captured records
cannot certify network inclusion, current availability, ownership
or mock-seed provenance.

## Evidence index

Every run is a $0 Stellar testnet demonstration with fresh controlled
accounts, a labelled mock and valueless TESTDOLLAR — controlled
batches only, zero market activity, no users, pilot or customer
contact. The December 16 event record lists video as optional; none was made.
PROOF.md keeps the runs apart; TESTNET.md is the full account.

| Record | What it is | Settle |
|---|---|---|
| `evidence/2026-12-16/manifest.json` | Run 1, original controlled capture: raw envelopes, results, metadata, headers, event, effects, state and lifetimes. KaratBid `CB2UDVFQBCGRDZFCM2MRYEGOHLRGEYQYRD6BVBON46X4MLIFUYR2AB2U` | `f646b05883c4cdd63322e0c65eb7f27e23ae83d59dd85cad70202f7d0e40e096`, ledger 6286291 |
| `evidence/2026-12-16/client-manifest.json` (+ `client-journey.json` summary) | Run 2, client-script repeat, now with raw receipts for all 27 transactions (envelopes, results, metadata, headers, event, effects, state, lifetimes), collected read-only 2026-12-16; the duplicate-settle check was a simulation outside the 27 included transactions. The earlier client summary stays beside it. KaratBid `CAQ3BIKZ5QO4O5MRCO4XW5ME56T2T6G4WEMY7SYOYA2P5RWIAORJHCAA` | `a39befd28090682fcc89eb1b26ecb640956716fe6262651fe92a2b0f842ea48a`, ledger 6287350 |
| `evidence/2026-12-16/client-safety-journey.json` | Run 3, the demonstrated shipped safety client, 2026-12-16T23:30:03-23:33:20Z: 27 transactions, fresh dated source record (3701.293 USD per XAUM token @1797463480), reference 89249499914, nets A 79787024918 and B 81609539920, exact W event, balances and read-backs in the record (15,172 bytes, SHA-256 `f59e05d8edcf922f0dad2ff12eaeb8075e5bb6372b71523c3a6011a181a6992d`). Raw receipts for all 27 journey transactions stand beside it in `evidence/2026-12-16/client-safety-manifest.json` (259,490 bytes, SHA-256 `928686d46a0ef06b532994c9c82dd389d9e102dc413d867a30a8f06e46a8d91b`, collected read-only 2026-12-17T00:16:20Z from public testnet RPC and Horizon; keeper transactions not included, reads and lifetimes as of collection, after the keeper pass), verified offline by `scripts/verify-journey.py` on the same terms as runs 1 and 2. KaratBid `CDZZFTUBIEQAOATSHEA3576RNFWYIHM5F5U756JVFQWRFJIOUY6PXSPW` | `b18c3c52c79e916118341d558bf9b3f3c33ab5443a74eb259eaba148486f0b0f`, ledger 6288063 |
| `evidence/2026-12-16/keeper-pass.json` | One successful keeper pass on run 3, 2026-12-16T23:33:38-23:34:45Z: matching settle event verified, 11 entries extended to 400000 ledgers, mock re-seeded from a fresh dated read of the same reading, state read back (7,988 bytes, SHA-256 `6bb0becd62b5a08185bb4d85d003eab2071c3cc1a77755685ecdd2c4bc363ecb`). One dated pass, not an uptime promise; extension is not restoration | — |
| Failures, in TESTNET.md | Outside the success count: a `TxBadAuthExtra` settle rejected at submission, a Friendbot 403, an unprepared asset transaction, a CLI deploy incompatibility, a run stopped by an operator time bound after acceptance — superseded only for completion, outcome and cause kept — a first safety attempt stopped by its own new event check after 25 transactions, and a second complete 27-transaction safety attempt whose keeper pass then stopped at the first TTL extension, after which the client was demonstrated once more rather than carried on the earlier bytes. Failure categories are kept apart: an included transaction, a rejected submission, a local stop, and a refused simulation are different outcomes. The duplicate-settle checks were simulations; contract error #28 is an error number, not an included extra transaction. | — |

## What is new here, and what is not

Net-after-deductions arithmetic is established: a spreadsheet or a
scrap-gold calculator can rank two quotes, and KaratBid claims no
novelty for the subtraction. The bidder supplies the percentage and three
deductions. The contract computes quoted net against the lot snapshot.
The calculator relies on operator-selected comparability. Its published
examples are manually reviewed exclusions. To use it, enter the stated
fields and select the basis manually; it declines to rank when the
operator marks terms incompatible, incomplete or outside eligibility,
naming the missing input, and a known zero is kept apart from a missing
fee. The narrower case is the shared record around the arithmetic — one
dated snapshot both offers price against, advisory ranking with the
seller's choice kept, buyer and seller authorising one transaction that
pays the seller-designated payout and marks the batch Sold, and a W id
attributing that transfer — so an independent reader can check the
accepted offer against the authorized transfer and recorded state.
MARKET.md tests that increment against a complete conventional baseline
on equal terms, including a counterexample where it adds nothing.
ML-DSA upgrade proposals and millisecond ledger reading are supporting
engineering, not the product. No demand, willingness to pay, time saved,
trust gained or pilot is claimed.

In each saved settlement the Horizon contract credit contains `contract_muxed` and `contract_muxed_id` equal to the W address and string '1' respectively. The RPC transfer event carries numeric `to_muxed_id` 1. Its recipient topic is the underlying payout contract. The ID attributes the transfer and creates no separate balance.

The underlying activity is real and large, which is a different claim
from demand for KaratBid. The World Gold Council reports 1,404.3 tonnes
recycled in 2025. Its definition (the separate WGC definitions page
retrieved in its Q2 2023 form, not a new 2025 methods statement) excludes
manufacturing process scrap and gold-for-gold trade-ins, so the figure
cannot size the proposed workshop segment. Consumer observations in 2009
and 2011 show historical differences in offers, on their reported bases.
Published terms reviewed December 16, 2026 differ in assay basis,
minimums and price day; no population or denominator was surveyed, so no
share of firms is claimed. MARKET.md carries the dated case, competitors,
a falsifiable synthetic receipt comparison, a trade matrix, and what
remains unproved. No users, pilot, customer quotes, savings or refiner
preference for Stellar payment is claimed.

## The benchmark, named exactly

The reference is the **USD price of one XAUM token** from a SEP-40 oracle
(RedStone on Stellar mainnet: `base()` = USD, `decimals()` = 8, verified by
unsigned simulation on 2026-12-14 (3677.605 USD per token at that read)).
That base and scale check is a separate observation from the one dated
price each recorded lot used (3673.695 at 2026-12-16T20:03:50Z for
runs 1 and 2; 3701.293 at 2026-12-16T23:24:40Z for run 3, TESTNET.md);
the observations are never blended. It is a per-token
reference, **never spot melt** — a token can carry a premium or discount to
the metal in it, and KaratBid makes no spot claim. The issuer defines one
token as one troy ounce of 99.99% LBMA gold, and the contract's stated
convention is:

```text
reference = floor( price_raw * gross_mg * karat * 10_000
                   / (24 * 311_034_768 * 10) )
```

`price_raw` is USD-per-XAUM-token at 8 decimals, `gross_mg` the agreed gross
weight in milligrams, `karat/24` the fine fraction, 31.1034768 g one troy
ounce, and the final 10 converts 8-decimal USD to the 7-decimal settlement
asset. Floor rounding at each stated step. `quote_reference` is public, so
anyone can recompute a lot's numbers before bidding. An offer is a payout
share of *this named reference* minus itemised deductions; the contract, not
the bidder, computes the quoted net after the three entered deductions,
and ranking is by that quoted net — in the test suite a 95% offer with
500.0000000 of deductions ranks below a 92% offer with 50.0000000.
Fees, assay differences, shipping or token restrictions outside those
three deductions can change what a seller receives, so the exact
phrase everywhere is quoted net after three stated deductions.

## How it works

1. `create_lot` — the seller opens a lot of karat batches. The contract reads
   the oracle once, refuses a stale, missing, wrong-base or
   wrong-scale feed, and one dated more than 300 seconds ahead of ledger time, and snapshots that one price for every offer.
2. `place_offer` — refiners bid payout basis points plus itemised refining,
   handling and assay deductions, with an expiry inside the lot's life.
3. `best_offer` — highest live net, ties to the earlier offer. It is
   advisory: the seller may accept any live offer, for example for
   location or trust, and the contract does not force the best net.
4. `accept_offer`, then `settle` / `settle_many` at handoff — both parties
   authorise, the settlement asset moves buyer to the seller or the
   seller-designated payout — that is all "direct" means here — and the
   batch is marked sold in the same transaction. An owner withdrawal
   from a payout account to the seller is a separate transaction. No escrow, no custody. A
   buyer who cannot pay fails the whole transaction; a sold batch cannot
   sell again; settlement re-checks the asset's 7 decimals and the underlying payout address's exact balance gain under the configured trusted asset, so a rescaled or short-delivering token fails whole; an accepted offer that lapses can be released by anyone so a
   no-show cannot lock a seller's gold.

Offers are capped at 64 live unexpired per batch, in per-batch lists, so
in local bounded tests spam does not make ranking uncallable or lock a sibling batch (Seven was the largest default-budget real-WASM settlement batch demonstrated in this harness. Sizes 1, 2, 4 and 7 ran under the default. Sizes 8 and 16 were metered with limits removed. The reported SDK shadow-budget behavior does not establish a network limit. Best-offer lookup and the pruning walk on 64 entries also have default-budget tests. Mock-all authorisation, host resource readings and native results do not establish network signature, size, footprint or throughput limits); dead entries
are pruned from the list only when it is full (their records stay readable
by id), while 64 live offers still refuse further offers — named, not hidden —
and a cancelled, expired, or committed batch reports no winner. Only a
pending accepted batch blocks cancelling a lot; a sold batch stays sold and
paid while the seller withdraws the still-open remainder.
Upgrade control is a single named admin with a one-day delay and cancel,
plus a Protocol 30 ML-DSA-44 signature (CAP-0087) over the contract, the
wasm hash and a monotonic nonce — stated as exactly that, nothing wider.
A seller may also name a muxed W payout (CAP-0084): one seller-owned
payout account, a seller-chosen 64-bit id in the token's transfer event (it need not equal the lot id, need not be unique, and concurrent lots can shift a guessed lot id; verify the mapping from the created lot), and
`scripts/ledger-ms-audit.py` reads CAP-0088 millisecond close times for
journey transactions. PROTOCOL30.md tables each CAP, its proof and its
bounds; TESTNET.md records the 2026-12-16 testnet journey, run and read back. `sh upgrade-proof/run.sh` proves that
path locally on real built WASM: an unauthorised proposal, an early
execution, a re-proposal inheriting the old delay, and a never-uploaded
hash all fail, and a same-layout replacement preserves config, lots,
offers and counters and settles an offer accepted before it. The shipped
contract still has no migration function and its schema version is a code
constant. `migration-proof/` measures that boundary on real WASM — a field
added or renamed traps instead of defaulting, a field removed is lost
quietly on the next write, a retyped field can read exact yet trap at
settlement — and tests a hypothetical migrating schema 2 (stored marker,
admin-only one-time migration, exact state, rollback on a missing record)
so the design is proven before it is needed. Its DESIGN.md names what is
not proven, unbounded records on a live chain first.

## Honest bounds

- Weight and karat are what the parties agree; the contract never claims to
  check physical truth, and there is no assay, insurance, or shipping here.
- A bid is not guaranteed funds until settlement lands.
- The settlement asset's own controls (a dollar SAC may be revocable and
  clawback-enabled) belong to its issuer and are not removed by KaratBid.
- Precious-metal dealer licensing, recordkeeping and anti-money-laundering
  duties vary by jurisdiction; this prototype claims no commercial
  compliance it has not earned.
- `web/index.html` is an arithmetic calculator only, not a wallet UI;
  it signs nothing and connects to no account. Same integer quote
  formula for supported inputs. The UI also bounds deduction entry.
- Demo figures in tests are synthetic and labelled synthetic. Controlled
  demo accounts are labelled controlled. No users, volume, or validation are
  claimed beyond what the records show.

## Weaknesses, named

- Trusted inputs: the configured oracle, reference token and settlement
  asset are chosen at `init` and not proved by the contract to be RedStone,
  XAUM or any particular dollar; a deployment is only as honest as that
  configuration, which is public in `config()`. `init` is a separate call
  after deployment, so a deployer must initialise before anyone else can.
- The snapshot is fixed for the lot's life. With `max_age_secs` up to a day
  and lots up to 14 days, settlement can price off a reference well behind
  the market; that certainty is the design, and it cuts both ways.
- No deposit or identity: this is a quote board with an atomic handoff,
  not a binding auction. Offers can be withdrawn before acceptance, a
  buyer may never settle (the lapsed batch can be released; a seller must
  release it before cancelling that lot), settlement needs both parties so
  either can refuse, and one person can bid from many addresses, including
  against their own lot from a second address. One free address can also
  fill all 64 live offer places on a batch for the lot's whole life.
- Only KaratBid itself is refused as payout: a seller who names a contract
  with no withdraw, or a classic address without the settlement trustline,
  can trap or block funds. The shipped payout account and a checked
  destination are the safe shape; there is no payout update. The classic
  muxed M path is tested locally only (missing trustline refused
  whole, then exact settle with its id); no chain proof for M.
- A reproducible dual-authorisation client (`client/journey.py`), a
  keyless replay and known-lot viewer (`scripts/replay.py`), an offline
  evidence verifier and a demo keeper now ship. The shipped safety
  client itself was demonstrated 2026-12-16T23:30:03-23:33:20Z in one
  complete fresh controlled testnet run of 27 transactions (TESTNET.md,
  evidence/2026-12-16/client-safety-journey.json), after earlier runs
  and failed attempts that are recorded there too; raw receipts for
  its 27 journey transactions were collected read-only afterwards
  (evidence/2026-12-16/client-safety-manifest.json, PROOF.md bounds). KaratBid v1 still has no counter
  getters, so lots cannot be enumerated except by trying known ids.
  One keeper pass succeeded on that run the same evening (11 entries
  extended, evidence/2026-12-16/keeper-pass.json) — one dated pass,
  not continuous uptime, and extension is not restoration; and any
  later change to client behaviour needs a fresh demonstration before
  anyone says the changed client ran.
- Upgrade control is one admin plus the ML-DSA key, with a one-day delay and
  no user veto; a new proposal replaces a pending one and restarts the
  delay, and a pending proposal never expires, so an old approved hash
  stays executable by the admin until cancelled or replaced. An upgrade
  can rewrite lots and rules; it cannot move a buyer's funds without that
  buyer's authorisation. A lost ML-DSA seed prevents fresh signing, though an already pending
  approved proposal can survive until cancelled or replaced; init does
  not prove the ML-DSA key has a known seed.
- KaratBid emits no events of its own yet, so an indexer must read calls and
  state (the token transfer event is the settlement witness). Bounds in
  code: 16 batches, 10 kg each, karat 8/9/10/14/18/22/24, payout up to
  12000 bps, lots one hour to 14 days, a $100,000 per-token price ceiling.
  All lots and offers are public (undercuts and last-second bids included),
  karat is a fixed set rather than fineness per mille, and deductions are
  fixed amounts. No wallet UI, users or pilot yet. The honest beachhead is
  agreed weight and karat with an in-person or agreed-assay handoff.
- The testnet demos are dated. Runs 1 and 2: mock price timestamp
  2026-12-16T20:03:50Z with a 43200-second maximum age. Equality passes:
  at 2026-12-17T08:03:50Z the age is exactly 43200; the earliest stale
  whole second is 2026-12-17T08:03:51Z, subject to ledger close, unless
  the labelled mock is re-seeded from a fresh dated read. Run 3's reading
  is 2026-12-16T23:24:40Z, stale for new lots at the earliest whole
  second 2026-12-17T11:24:41Z on the same terms; its keeper pass
  re-seeded the same reading and never re-dated it. For new lots, the
  recorded price first exceeds the 43,200-second age bound at age
  43,201 seconds. Actual storage
  lifetimes read 2026-12-16T21:59:23Z put run 1's labelled mock and
  TESTDOLLAR instances far sooner than KaratBid (around 2026-12-23 at
  five-second ledgers, earlier if ledgers close faster); TESTNET.md gives
  the ledger numbers, and run 3's keeper extension beside them. Each
  run's lot 1 batch is sold; a re-seed cannot reopen it. Testnet event
  retention is the network's, not ours; the captured evidence is the
  durable record.

## Run it

Four routes, kept apart. Only the last writes to a chain, and only when
a caller opts in explicitly. Files in this repository carry no
executable mode, so every command names its interpreter. The tested
environment is Unix (Linux); the upgrade signer reads `/dev/urandom`,
and other operating systems are unmeasured.

### 1. Keyless and offline

Python 3.10+, standard library only. Seconds, no network, no keys:

```
python3 scripts/verify-journey.py
python3 scripts/replay.py
sh scripts/judge-check.sh
python3 scripts/ledger-ms-audit.py --self-test
python3 scripts/muxed-w.py --self-test
python3 scripts/live-reference-check.py --self-test
```

`judge-check.sh` already runs the verifiers, all three replays and the self-tests,
after checking the evidence digests pinned in PROOF.md; the lines are
listed so each part can be run alone. If a digest differs, the copy is
not the recorded one — stop and re-fetch the revision rather than
editing the record to match.

### 2. Locked build and tests

Rust 1.100.0 with `wasm32v1-none` (`rust-toolchain.toml`), Stellar CLI
30.0.1, Node, and Python 3.10+. The first run needs network to fetch
locked crates; proof scripts use isolated target directories and can
take minutes. The client also needs stellar-sdk 17.0.2 in a virtual
environment outside the repository: `client/requirements.txt` names
the direct pin, and `client/requirements.lock` carries the exact
transitive versions with every file hash PyPI publishes for them
(`pip install --require-hashes -r client/requirements.lock`; the set
Linux and Python 3.12 resolved on 2026-12-16, named in that file). Self-tests that skip SDK-dependent cases
say so in their output, and a skipped case is not a passed one.

On Ubuntu, building the Stellar CLI from source needs two system
packages first. In a disposable build environment:

```
sudo apt-get update
sudo apt-get install -y --no-install-recommends pkg-config libdbus-1-dev
pkg-config --modversion dbus-1
cargo install --locked --version 30.0.1 stellar-cli
```

That install is the exact pin, with no fallback version: without
`dbus-1.pc` it stops in libdbus-sys, as a local run measured on
2026-12-16. The workflow at `ci/github-actions.yml` carries these steps
and makes the Python SDK import and its self-test branches mandatory
(`KARATBID_REQUIRE_SDK=1`). It ships inactive and hosted CI has never run
for this tree; no hosted CI pass is claimed. A later local CI-equivalent
run reused caches and the existing pinned CLI, ran no apt step and no CLI
install, and is not a clean empty-cache build.

```
cargo test --locked
cargo test --locked --manifest-path tools/upgrade-signer/Cargo.toml
KARATBID_REQUIRE_SDK=1 python3 client/journey.py --self-test
KARATBID_REQUIRE_SDK=1 python3 client/demo-keeper.py --self-test
python3 scripts/check-html-receipt.py
python3 scripts/check-html-receipt.py --self-test
node web/calculator.test.js
stellar contract build
sh upgrade-proof/run.sh
sh migration-proof/run.sh
```

Test counts measured 2026-12-16: `cargo test --locked` 45 (KaratBid
42, payout account 2, labelled mock 1), upgrade signer 5, real-WASM
upgrade proof 4, migration proof 7. Compare all three release sizes
and SHA-256 hashes with the table in PROOF.md before trusting a
rebuild. A different hash is a different artifact and needs its own
proof; the recorded journeys stay historical. Dated access record: on
2026-12-16 an anonymous cold clone at historical commit
`2ec177e3ebb0321c2fadcc3ca18307bb6bb8ff2c` ran the client self-test
and the offline verifier of that day, and an earlier clone that day
ran `cargo test --locked`. Build chronology, with scopes kept apart. An earlier clean build on 2026-12-16 covered 106 files and five evidence pins, with a fresh Cargo home, target and Python environment and an existing toolchain and CLI; it recorded 45 contract tests (42 + 2 + 1), 5 signer tests, 4 upgrade tests, 7 migration tests and three unchanged release pins. That is earlier build proof, not a full build of a later file set. A later local run of the workflow blocks covered the exact 109-file review baseline `92c6e1b6ffc04b3d60e5829640d531a482d01aeb`: three offline blocks passed; seven of eight build blocks passed, including four after a manual substitution; the exact pinned Stellar CLI install exited 101 because `pkg-config` could not find `dbus-1.pc`, and the remaining four blocks used an existing CLI 30.0.1. It did not exercise hosted checkout or setup steps. The workflow file ships inactive at `ci/github-actions.yml`, outside `.github/workflows/`; CI has never had a hosted run for this tree, and no hosted CI pass is claimed. A connector push that included the workflow path was refused, and a later relocated push without that path succeeded; a specific permission diagnosis was not proved, so none is claimed here. Any later file set needs its own clean build on its exact bytes. The exact revision is pinned at filing. Recovery is ordinary: a failed fetch is
re-run, a version mismatch is fixed by installing the pinned versions
above, and no step here needs a key or a wallet.

### 3. Optional unsigned oracle read

Read-only mainnet simulation, no funds and nothing signed. The oracle,
XAUM identifier, RPC endpoint and public passphrase are pinned inside
`scripts/live-reference.sh` and take no environment override, so a
stray variable cannot quietly point the read at another network or
asset. The only caller input is `STELLAR_SOURCE_ACCOUNT`, any public
mainnet account for the simulation shape, plus optional
`KARATBID_MAX_AGE_SECS` (default 43200). It is a bash script, not sh,
and success prints one dated JSON source record to standard output,
so redirect it to the file route 4 reads:

```
: "${STELLAR_SOURCE_ACCOUNT:?set STELLAR_SOURCE_ACCOUNT to any public mainnet account, simulation shape only}"
bash scripts/live-reference.sh > "$HOME/karatbid-source-record.json"
```

An unsuitable, stale or ambiguous response exits nonzero. A reading is
never re-dated: its own timestamp travels with it, or it is not used.

### 4. Explicit opt-in testnet writes

Nothing above needs this. It creates fresh controlled testnet accounts
and valueless TESTDOLLAR; never supply a real or house wallet, and keep
the private directory new, empty and outside this tree. Prerequisites
are route 2 built to the pinned release digests, the client
requirements installed, and the dated source record from route 3.
Dry run first — it is an actual read-only network preflight (pinned
testnet, protocol, endpoints, identifiers, WASM digests, CLI and the
source record against ledger time), reported separately from the
plan, with no keys generated, no Friendbot call and nothing signed:

```
KARATBID_PRIVATE_DIR="$HOME/karatbid-private-run"
python3 client/journey.py --private-dir "$KARATBID_PRIVATE_DIR" --dry-run --source-record "$HOME/karatbid-source-record.json"
```

Only then, the same record, never loose price values (the optional
`--price-raw`, `--price-timestamp` and `--reference-token` flags are
cross-checks that must agree with the record, nothing more):

```
KARATBID_PRIVATE_DIR="$HOME/karatbid-private-run"
python3 client/journey.py --private-dir "$KARATBID_PRIVATE_DIR" --execute --source-record "$HOME/karatbid-source-record.json"
```

The keeper works on that same private directory, dry by default, and
its write form needs a fresh dated source record of its own
(re-run route 3 into that file first; an old record is refused, never
re-dated):

```
python3 client/demo-keeper.py --private-dir "$KARATBID_PRIVATE_DIR"
python3 client/demo-keeper.py --private-dir "$KARATBID_PRIVATE_DIR" --execute --source-record "$HOME/karatbid-source-record.json"
```

A genuine new price can tie or reverse the recorded ranking; that is a
result to report, never a timestamp to shop for, and the client stops
explained rather than forcing the recorded order. An unknown
submission outcome stops the run for a read-back by exact hash — never
a blind retry, and never a second run in the same private directory.
The client generates its own ML-DSA seed inside that directory; the
standalone upgrade signer belongs to this route only, with its seed
outside the tree:

```
KARATBID_PRIVATE_DIR="$HOME/karatbid-private-run"
mkdir -p "$KARATBID_PRIVATE_DIR"
cargo run --manifest-path tools/upgrade-signer/Cargo.toml -- keygen --key-file "$KARATBID_PRIVATE_DIR/upgrade-seed"
```

## Status

Local contracts and tests in this repository (KaratBid, the seller-owned
payout account, the upgrade signer, and contracts/controlled-mock-oracle/,
a labelled test-only mock oracle, never a live feed), and a checkable
Stellar testnet journey run 2026-12-16 and recorded whole in TESTNET.md:
KaratBid `CB2UDVFQBCGRDZFCM2MRYEGOHLRGEYQYRD6BVBON46X4MLIFUYR2AB2U`,
labelled mock (`is_mock()` true)
`CDTF3I5MR4OJ2G5NS3SNNP245BQ2GAA3R3T34HH6B7L2A2WWPEO7DGBQ`,
seller payout account `CBQQZ6VZZTMEXMFKZR2YUYBJRZ6I275455YTAMZPWDYZW462JODZMGOP`,
TESTDOLLAR (a test dollar, not USDT0)
`CBETAZYU7KZNN5IPOYSL3XUSVRZJBWUG2MMFQT7OEV6ZJLUHQF7NQBBY`.
Lot 1 (18k, 100000 mg, reference 88584027686) drew a 9500 bps offer
netting 79154826301 and a 9200 bps offer netting 80997305471; the lower
headline won on net and settled directly to the muxed W payout, settle
`f646b05883c4cdd63322e0c65eb7f27e23ae83d59dd85cad70202f7d0e40e096`,
RPC transfer event to_muxed_id 1, then owner withdraw
`a1e5f255b7cb4de457ce52bc7d6233c010a054fdeee30126e848417e6e84e56f` to the seller. Raw integers are seven-decimal units.
An ML-DSA-44 upgrade proposal was made and cancelled, never executed,
and scripts/ledger-ms-audit.py audited all 27 journey transactions.
Controlled accounts, a labelled mock price, no users, no escrow or
custody by KaratBid, no assay or compliance claim; the duplicate-settle check was a simulation outside the 27
included transactions, and failure categories are kept apart in TESTNET.md; the optional
plain-seller lot was not run. TESTNET.md records the attempts and limits; the manifests contain the transaction lists.
No mainnet write is claimed. The shipped safety client then ran the
whole journey again fresh on 2026-12-16 (run 3 in the evidence index:
KaratBid `CDZZFTUBIEQAOATSHEA3576RNFWYIHM5F5U756JVFQWRFJIOUY6PXSPW`,
settle `b18c3c52c79e916118341d558bf9b3f3c33ab5443a74eb259eaba148486f0b0f`
at ledger 6288063, raw receipts collected read-only afterwards),
and one keeper pass on that run extended 11 entries — one dated pass, not uptime.
Controlled accounts, a labelled mock and TESTDOLLAR throughout; no
users, pilot or customer contact, and the December 16 event record lists video as optional;
none was made.

## Credits and licence

Soroban SDK (Stellar Development Foundation), SEP-40 oracle interface,
RedStone SEP-40 feed on Stellar, Matrixdock XAUM token definition,
RustCrypto ml-dsa (upgrade signer). MIT.
