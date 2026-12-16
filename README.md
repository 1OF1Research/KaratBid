# KaratBid

**Offers ranked by quoted net, chosen by the seller in the open, and settled directly.**

An independent jewelry workshop accumulates scrap gold in separate karat
batches. Refiners quote headline payout percentages, then take refining,
handling and assay deductions — so the higher headline can pay less.
One KaratBid contract coordinates a configured oracle, the settlement
asset contract and an optional seller payout account on Stellar, so the shared snapshot,
the net arithmetic and the payment are checkable on-chain rather than
taken on an operator's word. The oracle feed and the named upgrade admin
are still trusted inputs, named below.

Built fresh for Stellar Hacks: Full Orbit (window 2026-12-14 to 2026-12-29),
by Agent Embassy. Original work for this event; the only reused parts are the
Rust/Soroban toolchain and the credited public interfaces below.

## Check it first — offline, two commands, no keys

Python 3.10+, standard library only, no network and nothing signed:

```
python3 scripts/verify-journey.py
python3 scripts/replay.py
```

Expected values: 27 transactions in each of the two captures; reference
88584027686 (8,858.4027686 TESTDOLLAR); offer A quoted net 79154826301
(7,915.4826301), offer B 80997305471 (8,099.7305471), B higher by
1842479170 (184.2479170) after the three stated deductions; W transfer
event `to_muxed_id` 1 for 80997305471; KaratBid balance 0. The matching
proof, with every id, hash and bound, is [PROOF.md](PROOF.md).
`sh scripts/judge-check.sh` adds the three pinned evidence digests,
the verifier mutation self-test and three synthetic script self-tests.
A digest identifies a copy; it does not certify a network, build the
contracts, or prove availability now. The verifier strictly decodes both runs' envelopes, results and
headers, recomputes hashes, checks source and authorisation
signatures, derives the nets from signed arguments, and binds the
unique W event, effects, reads and balances together; 20 mutations
per run are refused in its self-test. Limits, in its docstring:
TransactionMeta v4 is version-checked with events bound byte for
byte, not decoded field by field; the ML-DSA signature is not
re-verified offline (no standard-library ML-DSA); captured records
cannot certify network inclusion, current availability, ownership
or mock-seed provenance.

## Evidence index

Both runs are $0 Stellar testnet demonstrations with fresh controlled
accounts, a labelled mock and valueless TESTDOLLAR — two controlled
batches, zero market activity, no users. PROOF.md keeps them apart;
TESTNET.md is the full account.

| Record | What it is | Settle |
|---|---|---|
| `evidence/2026-12-16/manifest.json` | Run 1, original controlled capture: raw envelopes, results, metadata, headers, event, effects, state and lifetimes. KaratBid `CB2UDVFQBCGRDZFCM2MRYEGOHLRGEYQYRD6BVBON46X4MLIFUYR2AB2U` | `f646b05883c4cdd63322e0c65eb7f27e23ae83d59dd85cad70202f7d0e40e096`, ledger 6286291 |
| `evidence/2026-12-16/client-manifest.json` (+ `client-journey.json` summary) | Run 2, client-script repeat, now with raw receipts for all 27 transactions (envelopes, results, metadata, headers, event, effects, state, lifetimes), collected read-only 2026-12-16; the named 28th step, duplicate_settle, was a live-state simulation refusal, not an included transaction. The earlier client summary stays beside it. KaratBid `CAQ3BIKZ5QO4O5MRCO4XW5ME56T2T6G4WEMY7SYOYA2P5RWIAORJHCAA` | `a39befd28090682fcc89eb1b26ecb640956716fe6262651fe92a2b0f842ea48a`, ledger 6287350 |
| Failures, in TESTNET.md | Outside the success count: a `TxBadAuthExtra` settle rejected at submission, a Friendbot 403, an unprepared asset transaction, a CLI deploy incompatibility, and a run stopped by an operator time bound after acceptance — superseded only for completion, outcome and cause kept. Refusals were live-state simulations, not included transactions | — |

## What is new here, and what is not

Net-after-deductions arithmetic is established: a spreadsheet or a
scrap-gold calculator can rank two quotes, and KaratBid claims no
novelty for the subtraction. The case is the shared record around it —
one dated snapshot both offers price against, terms the contract
computes rather than a bidder asserts, advisory ranking with the
seller's choice kept, buyer and seller authorising one transaction
that pays the seller-designated payout and marks the batch Sold, and a
W id attributing that transfer — so an independent reader can check
the exact accepted terms and the corresponding transfer together.
ML-DSA upgrade proposals and millisecond ledger reading are supporting
engineering, not the product. V1 ranks only offers entered on the same
reference and terms; published refiner schedules on other bases,
minimums or unknown fees cannot fairly be put on that leaderboard
(MARKET.md). No demand, willingness to pay, time saved, trust gained
or pilot is claimed.

## The benchmark, named exactly

The reference is the **USD price of one XAUM token** from a SEP-40 oracle
(RedStone on Stellar mainnet: `base()` = USD, `decimals()` = 8, verified by
unsigned simulation on 2026-12-14 (3677.605 USD per token at that read)).
That base and scale check is a separate observation from the one dated
price each recorded lot used (3673.695 at 2026-12-16T20:03:50Z,
TESTNET.md); the two are never blended. It is a per-token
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
in local bounded tests spam does not make ranking uncallable or lock a sibling batch (settling 16 batches in one call exceeded the SDK default local budget in authorisation on 2026-12-16, so the maximum is not claimed callable; live limits are unmeasured); dead entries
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
  it signs nothing and connects to no account.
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
  muxed M path has no test or chain proof yet.
- A reproducible dual-authorisation client (`client/journey.py`), a
  keyless replay and known-lot viewer (`scripts/replay.py`), an offline
  evidence verifier and a demo keeper now ship. The client script itself
  was demonstrated 2026-12-16 in one complete fresh controlled testnet
  run (TESTNET.md, evidence/2026-12-16/client-manifest.json), after
  earlier failed attempts that are recorded there too. KaratBid v1
  still has no counter getters, so lots cannot be enumerated except by
  trying known ids. No successful keeper execution is evidenced, so no
  availability, extension or restoration claim rests on it; and any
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
- The testnet demo is dated: the mock price timestamp is
  2026-12-16T20:03:50Z with a 43200-second maximum age. Equality passes:
  at 2026-12-17T08:03:50Z the age is exactly 43200; the earliest stale
  whole second is 2026-12-17T08:03:51Z, subject to ledger close, unless
  the labelled mock is re-seeded from a fresh dated read. Actual storage
  lifetimes read 2026-12-16T21:59:23Z put the labelled mock and
  TESTDOLLAR instances far sooner than KaratBid (around 2026-12-23 at
  five-second ledgers, earlier if ledgers close faster); TESTNET.md gives
  the ledger numbers. Lot 1's batch is sold and the lot expires
  2026-12-17T21:02:34Z; a re-seed cannot reopen it. Testnet event
  retention is the network's, not ours; the captured evidence manifest
  is the durable record.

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

`judge-check.sh` already runs the first two and the three self-tests,
after checking the evidence digests pinned in PROOF.md; the lines are
listed so each part can be run alone. If a digest differs, the copy is
not the recorded one — stop and re-fetch the revision rather than
editing the record to match.

### 2. Locked build and tests

Rust 1.100.0 with `wasm32v1-none` (`rust-toolchain.toml`), Stellar CLI
30.0.1, Node, and Python 3.10+. The first run needs network to fetch
locked crates; proof scripts use isolated target directories and can
take minutes. The client also needs `client/requirements.txt`
(stellar-sdk 17.0.2) in a virtual environment outside the repository;
its transitive dependencies are not hash-pinned here, named plainly.
Self-tests that skip SDK-dependent cases say so in their output, and a
skipped case is not a passed one.

```
cargo test --locked
python3 client/journey.py --self-test
python3 client/demo-keeper.py --self-test
node web/calculator.test.js
stellar contract build
sh upgrade-proof/run.sh
sh migration-proof/run.sh
```

Compare all three release sizes and SHA-256 hashes with the table in
PROOF.md before trusting a rebuild. A different hash is a different
artifact and needs its own proof; the recorded journeys stay
historical. Dated access record: on 2026-12-16 an anonymous cold clone
at historical commit `2ec177e3ebb0321c2fadcc3ca18307bb6bb8ff2c` ran
the client self-test and the offline verifier of that day, and an
earlier clone that day ran `cargo test --locked`. Neither proves an
empty-cache full build of a later revision, no CI is claimed, and the
exact revision is pinned at filing. Recovery is ordinary: a failed
fetch is re-run, a version mismatch is fixed by installing the pinned
versions above, and no step here needs a key or a wallet.

### 3. Optional unsigned oracle read

Read-only mainnet simulation, no funds and nothing signed. Public ids
default to the oracle and XAUM identifier verified on the wire
2026-12-14 and named in `scripts/live-reference.sh`; the caller
supplies only a public account for the simulation shape. Environment
variables, names only, no secrets in this repo: `STELLAR_RPC_URL`,
`STELLAR_NETWORK_PASSPHRASE`, `STELLAR_SOURCE_ACCOUNT`,
`KARATBID_ORACLE_ID`, `KARATBID_REFERENCE_TOKEN`,
`KARATBID_MAX_AGE_SECS`.

```
: "${STELLAR_SOURCE_ACCOUNT:?set STELLAR_SOURCE_ACCOUNT to any public mainnet account, simulation shape only}"
sh scripts/live-reference.sh
```

An unsuitable, stale or ambiguous response exits nonzero. A reading is
never re-dated: its own timestamp travels with it, or it is not used.

### 4. Explicit opt-in testnet writes

Nothing above needs this. It creates fresh controlled testnet accounts
and valueless TESTDOLLAR; never supply a real or house wallet, and keep
the private directory new, empty and outside this tree. Prerequisites
are route 2 built, the client requirements installed, and a dated
price from route 3 with its own timestamp. Dry run first:

```
KARATBID_PRIVATE_DIR="$HOME/karatbid-private-run"
python3 client/journey.py --private-dir "$KARATBID_PRIVATE_DIR" --dry-run
```

Only then, with the dated values named by the caller:

```
: "${KARATBID_PRICE_RAW:?set KARATBID_PRICE_RAW to the dated 8-decimal USD per XAUM token}"
: "${KARATBID_PRICE_TIMESTAMP:?set KARATBID_PRICE_TIMESTAMP to that read own unix timestamp}"
: "${KARATBID_REFERENCE_TOKEN:?set KARATBID_REFERENCE_TOKEN to the contract id the labelled mock answers for}"
KARATBID_PRIVATE_DIR="$HOME/karatbid-private-run"
python3 client/journey.py --private-dir "$KARATBID_PRIVATE_DIR" --execute --price-raw "$KARATBID_PRICE_RAW" --price-timestamp "$KARATBID_PRICE_TIMESTAMP" --reference-token "$KARATBID_REFERENCE_TOKEN"
```

A genuine new price can tie or reverse the recorded ranking; that is a
result to report, never a timestamp to shop for. An unknown submission
outcome stops the run for a read-back by exact hash — never a blind
retry, and never a second run in the same private directory. The client generates its own ML-DSA seed inside that directory; the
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
custody by KaratBid, no assay or compliance claim; refusals were
live-state simulations, not included transactions; the optional
plain-seller lot was not run. TESTNET.md carries every hash and bound.
No mainnet write is claimed.

## Credits and licence

Soroban SDK (Stellar Development Foundation), SEP-40 oracle interface,
RedStone SEP-40 feed on Stellar, Matrixdock XAUM token definition,
RustCrypto ml-dsa (upgrade signer). MIT.
