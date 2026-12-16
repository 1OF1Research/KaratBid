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

## The benchmark, named exactly

The reference is the **USD price of one XAUM token** from a SEP-40 oracle
(RedStone on Stellar mainnet: `base()` = USD, `decimals()` = 8, verified by
unsigned simulation on 2026-12-14 (3677.605 USD per token at that read)). It is a per-token
reference, **never spot melt** — a token can carry a premium or discount to
the metal in it, and KaratBid makes no spot claim. The issuer defines one
token as one troy ounce of 99.99% LBMA gold, and the contract's stated
convention is:

```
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
three deductions can change realised proceeds.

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
   authorise, the settlement asset moves directly buyer to the seller or the
   seller-named payout, and the
   batch is marked sold in the same transaction. No escrow, no custody. A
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
  run (TESTNET.md, evidence/2026-12-16/client-journey.json), after
  earlier failed attempts that are recorded there too. KaratBid v1
  still has no counter getters, so lots cannot be enumerated except by
  trying known ids.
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

Prerequisites: Rust 1.100.0 with `wasm32v1-none` (`rust-toolchain.toml`),
Stellar CLI 30.0.1, Node, and Python 3.10+. The client also needs
`client/requirements.txt` (stellar-sdk 17.0.2). The first run needs
network to fetch locked crates and Python packages; proof scripts no
longer default to offline and use isolated target directories. No CI or
public-URL clean clone is claimed yet, so other versions are unmeasured.

```
cargo test --locked              # full suite, mock oracle labelled a mock
python3 scripts/verify-journey.py # offline evidence verification
python3 scripts/replay.py         # keyless captured-history replay
python3 client/journey.py --self-test
python3 client/demo-keeper.py --self-test
node web/calculator.test.js      # calculator bounds and exact arithmetic
stellar contract build           # WASM for deployment
sh upgrade-proof/run.sh          # real-WASM delayed-upgrade proof, local only
sh migration-proof/run.sh        # layout-change boundary + migration design, local only
python3 scripts/ledger-ms-audit.py --self-test   # CAP-0088 reader
python3 scripts/muxed-w.py --self-test           # CAP-0084 W strkey
cargo run --manifest-path tools/upgrade-signer/Cargo.toml -- keygen --key-file <path outside repo>
```

Environment variables (names only, no secrets in this repo):
`STELLAR_RPC_URL`, `STELLAR_NETWORK_PASSPHRASE`, `STELLAR_SOURCE_ACCOUNT`
(required by `scripts/live-reference.sh`: any public mainnet account, for the
unsigned simulation shape only), `KARATBID_ORACLE_ID`,
`KARATBID_REFERENCE_TOKEN`, `KARATBID_MAX_AGE_SECS`.

Read-only live reference check (unsigned simulation, no funds):

```
stellar contract invoke --id <oracle> --source-account <any public account> \
  --send=no --rpc-url https://mainnet.sorobanrpc.com \
  --network-passphrase "Public Global Stellar Network ; September 2015" -- base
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
