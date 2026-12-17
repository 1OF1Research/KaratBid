# Layout-changing upgrades — measured boundary and adoption design

Test-only. Shipped KaratBid (schema 1) has no migration function, and
`schema_version()` is a code constant, not stored state. This packet says
what that means firsthand (tests/migration.rs, real WASM, local host), and
prices the real thing before anyone needs it.

## What a naive layout change does today

Measured on real WASM through the contract's own delayed-admin path, one
fresh contract per plant (tests/migration.rs; run.sh prints the
measured hashes and test output). Four directions, four different answers:

- **Field added** (`Lot.cancelled_at`) or **renamed** (`cancelled` to
  `withdrawn`): the old lot does not decode at all. A host trap, not a
  named contract error and never a silently defaulted value; every path
  that touches a lot is down, settlement of an already-accepted offer
  included, and no money moves. Unchanged records (config, the offer)
  keep reading exact. A careless upgrade bricks the changed records until
  a further delayed upgrade replaces the code; it does not quietly
  corrupt amounts.
- **Field removed** (`Lot.created_at`): the quiet direction. The extra
  stored key is ignored, the lot reads and works, and the first write
  under the new code drops the field for good — v1 code then traps on the
  rewritten record. Data loss with no error anywhere.
- **Field retyped** (`Batch.karat` u32 to u64): the deceptive one. The
  stored record reads back exact under the retyped code on this local
  host, so a read-only check would call the upgrade safe, yet settling
  the accepted offer traps and no money moves; the failed call rolls
  back whole and v1 reads the untouched record exact again. Only this
  widening, this value, and this host are measured.

## The tested migration shape

The `migrating` variant (variants.py) is a hypothetical schema 2 adding
`Lot.cancelled_at` and `Offer.settled_at`, with:

- a stored schema marker, written at fresh init and last in migration, so
  code version and state version can never be confused again;
- lot/offer reads and lot creation gated on the marker, naming
  `MigrationPending` instead of trapping, while config and the upgrade
  path stay readable so the admin can always migrate or replace the code;
- admin-only, one-time `migrate()`, reachable only after the existing
  one-day delayed upgrade executes (schema-1 code has no such function, so
  early migration is not a check that can be skipped — the function is
  absent); re-runs refused as `AlreadyMigrated`;
- every record the counters name must be present, else the whole
  transaction fails and rolls back — never half-migrated, never skipped;
- new fields `0 = not recorded` for old records, including a lot cancelled
  under schema 1, whose cancellation time is unknown and is not invented;
- counters, batch-offer lists, config, and every old field carried exact;
  a pre-upgrade accepted offer settles after migration for its exact net.

## What this does not prove, and the real price

- **Unbounded records.** `migrate()` walks every lot and offer in one
  transaction, proven at the counts the test runs (8 lots, 3 offers, local
  host). A live contract's counters are unbounded, and a Stellar
  transaction has read/write and instruction limits this local test does
  not price. Before any real layout change: read the live counters, measure
  per-record footprint by simulation, and if one transaction does not fit
  with margin, ship the paginated form instead — a stored cursor, bounded
  batches, business paths gated until the cursor passes both counters,
  counters frozen for the duration (no new lots or offers mid-migration),
  and the same refusal/rollback tests per batch. That is a design of its
  own, roughly the size of this proof again plus simulation measurements,
  not a flag on this code.
- **Archived records.** Persistent entries past their TTL need restoration
  before they can be read or migrated; the missing-record plant proves the
  migration refuses rather than skips, not that restoration is wired.
- **The future layout.** This proves one additive-fields migration. A
  retype, rename, enum change, or key change needs its own old-shape types,
  its own conversion rules (a retype must name what happens to values that
  do not fit), and its own run of this harness.
- **Chain behaviour.** Local test host only: no network, contract ID,
  transaction hash, resource measurement, or fee exists or is claimed.
- **Governance is unchanged.** One named admin, one-day delay, cancel. The
  migration inherits that; it does not widen or strengthen it.

## Adoption order

Nothing here changes shipped bytes. If this proof is adopted into the
repository, it goes in after the settlement fix and the same-layout upgrade
proof, rerun on whichever contract bytes were adopted (`run.sh` rebuilds v1
from the repository it sits in, and variants.py fails loudly if the source
drifted from its anchors). Shipped schema 1 still has no migration function
and the README must keep saying so; what changes is that the boundary is
measured and the migration design is tested before it is needed.
