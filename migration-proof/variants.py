#!/usr/bin/env python3
"""Generate one test-only layout-changing KaratBid variant, in place.

Usage: variants.py <lib.rs> <added|renamed|retyped|removed|migrating>

Every edit is anchored on exact shipped text and counted; a drifted source
fails loudly instead of producing a variant that is not what its name says.
None of these variants is shipped code. `added`/`renamed`/`retyped`/
`removed` are the naive replacements a careless upgrade might propose.
`migrating` is a hypothetical v2 that adds Lot.cancelled_at and
Offer.settled_at together with the migration such a change would need;
it exists only so that design can be tested on real WASM before anyone
needs it. See DESIGN.md for what it does not prove (unbounded state).
"""
import sys

path, variant = sys.argv[1], sys.argv[2]
s = open(path).read()


def sub(old, new, count=1):
    global s
    if s.count(old) != count:
        sys.exit(f"{variant}: anchor count {s.count(old)} != {count}: {old[:80]!r}")
    s = s.replace(old, new)


sub("pub const SCHEMA_VERSION: u32 = 1;", "pub const SCHEMA_VERSION: u32 = 2;")

if variant == "added":
    sub("    pub cancelled: bool,\n", "    pub cancelled: bool,\n    pub cancelled_at: u64,\n")
    sub("            cancelled: false,\n", "            cancelled: false,\n            cancelled_at: 0,\n")
elif variant == "renamed":
    if s.count("cancelled") < 5:
        sys.exit("renamed: cancelled anchor drifted")
    s = s.replace("cancelled", "withdrawn")
elif variant == "retyped":
    sub("pub struct Batch {\n    pub karat: u32,\n", "pub struct Batch {\n    pub karat: u64,\n")
    sub("                karat: b.karat,\n", "                karat: b.karat as u64,\n")
elif variant == "removed":
    sub("    pub created_at: u64,\n", "")
    sub("            created_at: now,\n", "")
elif variant == "migrating":
    # New fields, with 0 meaning "not recorded" (never a fabricated time).
    sub("    pub cancelled: bool,\n",
        "    pub cancelled: bool,\n    /// 0 = not cancelled, or cancelled before schema 2 recorded it.\n    pub cancelled_at: u64,\n")
    sub("            cancelled: false,\n", "            cancelled: false,\n            cancelled_at: 0,\n")
    sub("    pub status: OfferStatus,\n}\n",
        "    pub status: OfferStatus,\n    /// 0 = not settled, or settled before schema 2 recorded it.\n    pub settled_at: u64,\n}\n")
    sub("            status: OfferStatus::Live,\n", "            status: OfferStatus::Live,\n            settled_at: 0,\n")
    sub("    PayoutIsContract = 40,\n}",
        "    PayoutIsContract = 40,\n    MigrationPending = 41,\n    AlreadyMigrated = 42,\n"
        "    MigrationRecordMissing = 43,\n    UnsupportedSchema = 44,\n}")
    # The schema-1 shapes, kept only to read what schema 1 wrote. Storage
    # holds field names, not struct names, so these read the old records.
    sub("#[contracttype]\n#[derive(Clone, Debug, PartialEq)]\npub struct UpgradeProposal {",
        '''#[contracttype]
#[derive(Clone, Debug, PartialEq)]
pub struct LotV1 {
    pub seller: Address,
    pub payout: Address,
    pub payout_id: Option<u64>,
    pub payout_strkey: String,
    pub snapshot_price_raw: i128,
    pub snapshot_timestamp: u64,
    pub created_at: u64,
    pub expires_at: u64,
    pub cancelled: bool,
    pub batches: Vec<Batch>,
}

#[contracttype]
#[derive(Clone, Debug, PartialEq)]
pub struct OfferV1 {
    pub lot_id: u64,
    pub batch_index: u32,
    pub buyer: Address,
    pub payout_bps: u32,
    pub refining: i128,
    pub handling: i128,
    pub assay: i128,
    pub net: i128,
    pub expires_at: u64,
    pub status: OfferStatus,
}

#[contracttype]
#[derive(Clone, Debug, PartialEq)]
pub struct UpgradeProposal {''')
    sub("    UpgradeNonce,\n}", "    UpgradeNonce,\n    Schema,\n}")
    # A fresh schema-2 install is already migrated; only an upgrade from
    # schema 1 (which stored no marker) arrives without one.
    sub('        env.storage().instance().set(&Key::NextOffer, &1u64);\n',
        '        env.storage().instance().set(&Key::NextOffer, &1u64);\n'
        '        env.storage().instance().set(&Key::Schema, &SCHEMA_VERSION);\n')
    # New lots must not mix new-layout records into unmigrated state.
    sub("        let cfg = Self::cfg(&env)?;\n        if batches.is_empty()",
        "        let cfg = Self::cfg(&env)?;\n        Self::require_migrated(&env)?;\n        if batches.is_empty()")
    sub("            offer.status = OfferStatus::Settled;\n",
        "            offer.status = OfferStatus::Settled;\n            offer.settled_at = now;\n")
    sub("        lot.cancelled = true;\n",
        "        lot.cancelled = true;\n        lot.cancelled_at = env.ledger().timestamp();\n")
    # Every lot/offer read names the pending migration instead of trapping
    # on a layout it cannot decode. Config and upgrade paths stay readable
    # so the admin can always migrate or propose a different replacement.
    sub("    fn lot(env: &Env, id: u64) -> Result<Lot, Error> {\n",
        "    fn lot(env: &Env, id: u64) -> Result<Lot, Error> {\n        Self::require_migrated(env)?;\n")
    sub("    fn offer(env: &Env, id: u64) -> Result<Offer, Error> {\n",
        "    fn offer(env: &Env, id: u64) -> Result<Offer, Error> {\n        Self::require_migrated(env)?;\n")
    sub("    pub fn pending_upgrade(env: Env) -> Option<UpgradeProposal> {",
        '''    /// Stored schema marker. None means schema 1 wrote this state and
    /// no migration has run; `schema_version()` alone is only the code.
    pub fn stored_schema(env: Env) -> Option<u32> {
        env.storage().instance().get(&Key::Schema)
    }

    /// One-time schema 1 -> 2 migration, admin only. Reachable only after
    /// the delayed upgrade has executed, because schema-1 code has no such
    /// function. Every record the counters name must be present: a missing
    /// one fails the whole transaction, so state is never half-migrated
    /// and never silently skipped. The marker is written last. Bounds:
    /// one transaction walks every lot and offer, so this shape is proven
    /// only at the record counts its test runs; a contract with unbounded
    /// records needs a paginated cursor design instead (DESIGN.md).
    pub fn migrate(env: Env) -> Result<(), Error> {
        let cfg = Self::cfg(&env)?;
        cfg.admin.require_auth();
        match env.storage().instance().get::<_, u32>(&Key::Schema) {
            Some(SCHEMA_VERSION) => return Err(Error::AlreadyMigrated),
            Some(_) => return Err(Error::UnsupportedSchema),
            None => {}
        }
        let next_lot: u64 = env.storage().instance().get(&Key::NextLot).unwrap_or(1);
        for id in 1..next_lot {
            let o: LotV1 = env
                .storage()
                .persistent()
                .get(&Key::Lot(id))
                .ok_or(Error::MigrationRecordMissing)?;
            Self::put_lot(&env, id, &Lot {
                seller: o.seller,
                payout: o.payout,
                payout_id: o.payout_id,
                payout_strkey: o.payout_strkey,
                snapshot_price_raw: o.snapshot_price_raw,
                snapshot_timestamp: o.snapshot_timestamp,
                created_at: o.created_at,
                expires_at: o.expires_at,
                cancelled: o.cancelled,
                cancelled_at: 0,
                batches: o.batches,
            });
        }
        let next_offer: u64 = env.storage().instance().get(&Key::NextOffer).unwrap_or(1);
        for id in 1..next_offer {
            let o: OfferV1 = env
                .storage()
                .persistent()
                .get(&Key::Offer(id))
                .ok_or(Error::MigrationRecordMissing)?;
            Self::put_offer(&env, id, &Offer {
                lot_id: o.lot_id,
                batch_index: o.batch_index,
                buyer: o.buyer,
                payout_bps: o.payout_bps,
                refining: o.refining,
                handling: o.handling,
                assay: o.assay,
                net: o.net,
                expires_at: o.expires_at,
                status: o.status,
                settled_at: 0,
            });
        }
        env.storage().instance().set(&Key::Schema, &SCHEMA_VERSION);
        Ok(())
    }

    pub fn pending_upgrade(env: Env) -> Option<UpgradeProposal> {''')
    sub("    fn cfg(env: &Env) -> Result<Config, Error> {",
        '''    fn require_migrated(env: &Env) -> Result<(), Error> {
        match env.storage().instance().get::<_, u32>(&Key::Schema) {
            Some(SCHEMA_VERSION) => Ok(()),
            Some(_) => Err(Error::UnsupportedSchema),
            None => Err(Error::MigrationPending),
        }
    }

    fn cfg(env: &Env) -> Result<Config, Error> {''')
else:
    sys.exit(f"unknown variant {variant}")

open(path, "w").write(s)
print(f"variant {variant} written")
