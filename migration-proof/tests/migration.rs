//! Layout-changing upgrade proof, local Soroban test environment only.
//!
//! The same-layout proof next door (upgrade-proof/) left one named gap:
//! KaratBid has no migration function and `schema_version` is a code
//! constant, so nobody knew what a layout-changing replacement would do
//! to stored lots and offers. This crate answers that firsthand, plants
//! first, on real WASM built by the genuine Stellar CLI (run.sh):
//!
//! 1. Naive replacements (variants.py): a field added to Lot, a field
//!    renamed, a field retyped, a field removed -- each proposed through
//!    the contract's own delayed-admin path, exactly as a careless
//!    upgrade would be, with the stored state read back after.
//! 2. A hypothetical migrating v2 (Lot.cancelled_at + Offer.settled_at,
//!    stored schema marker, admin-only one-time migration), tested for
//!    exact state, gates, refusal, rollback, and counters.
//!
//! Bound, named plainly: the migrating v2 is test-only design proof, not
//! shipped code and not a promise that any future layout is this one.
//! Its migration walks every record in one transaction, proven here at
//! the record counts these tests run; unbounded records on a live chain
//! would need the paginated design in DESIGN.md. The oracle is the
//! labelled controlled mock; all figures are synthetic. Nothing here
//! touches a network, wallet, or chain.

use controlled_mock_oracle::{ControlledMockOracle, ControlledMockOracleClient};
use karatbid::{
    Batch, BatchInput, BatchStatus, Error, KaratBidClient, OfferStatus, UPGRADE_DELAY_SECS,
};
use soroban_sdk::{
    contractclient, contracterror, contracttype, symbol_short,
    testutils::{Address as _, Ledger as _},
    token, vec, Address, Bytes, BytesN, Env, String, Map, Symbol, Val, Vec,
};

const NOW: u64 = 1_000_000;
// Synthetic ML-DSA-44 test seed only; deployment keys live outside the repo.
const PQ_SEED: [u8; 32] = [7u8; 32];
fn pq_key(env: &Env) -> BytesN<1312> { BytesN::from_array(env, &karatbid_upgrade_signer::verifying_key(&PQ_SEED)) }
fn pq_sign(env: &Env, contract: &Address, hash: &BytesN<32>, nonce: u64) -> BytesN<2420> {
    let b = contract.to_string().to_bytes();
    let mut v = std::vec![0u8; b.len() as usize]; b.copy_into_slice(&mut v);
    BytesN::from_array(env, &karatbid_upgrade_signer::sign(&PQ_SEED, &std::string::String::from_utf8(v).unwrap(), &hash.to_array(), nonce))
}

const PRICE: i128 = 360_000_000_000; // synthetic $3,600.00000000 per token
const DAY: u64 = 86_400;

// ----- schema-2 view of the hypothetical migrating variant -----

#[contracterror]
#[derive(Clone, Copy, Debug, PartialEq)]
#[repr(u32)]
pub enum Error2 {
    MigrationPending = 41,
    AlreadyMigrated = 42,
    MigrationRecordMissing = 43,
    UnsupportedSchema = 44,
}

#[contracttype]
#[derive(Clone, Debug, PartialEq)]
pub struct Lot2 {
    pub seller: Address,
    pub payout: Address,
    pub payout_id: Option<u64>,
    pub payout_strkey: String,
    pub snapshot_price_raw: i128,
    pub snapshot_timestamp: u64,
    pub created_at: u64,
    pub expires_at: u64,
    pub cancelled: bool,
    pub cancelled_at: u64,
    pub batches: Vec<Batch>,
}

#[contracttype]
#[derive(Clone, Debug, PartialEq)]
pub struct Offer2 {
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
    pub settled_at: u64,
}

#[contractclient(name = "V2Client")]
pub trait KaratBidV2 {
    fn stored_schema(env: Env) -> Option<u32>;
    fn migrate(env: Env) -> Result<(), Error2>;
    fn get_lot(env: Env, lot_id: u64) -> Result<Lot2, Error2>;
    fn get_offer(env: Env, offer_id: u64) -> Result<Offer2, Error2>;
    fn create_lot(
        env: Env,
        seller: Address,
        batches: Vec<BatchInput>,
        duration_secs: u64,
    ) -> Result<u64, Error2>;
    fn cancel_lot(env: Env, seller: Address, lot_id: u64) -> Result<(), Error2>;
    fn settle(env: Env, offer_id: u64) -> Result<i128, Error2>;
}

fn wasm(var: &str) -> std::vec::Vec<u8> {
    let path = std::env::var(var).unwrap_or_else(|_| panic!("{var} not set; run via run.sh"));
    let bytes = std::fs::read(&path).unwrap_or_else(|e| panic!("read {path}: {e}"));
    assert!(bytes.len() > 1_000, "{var} is implausibly small");
    bytes
}

struct Rig {
    env: Env,
    id: Address,
    client: KaratBidClient<'static>,
    oracle: ControlledMockOracleClient<'static>,
    pay: token::Client<'static>,
    pay_admin: token::StellarAssetClient<'static>,
    seller: Address,
    buyer: Address,
}

fn rig(start_wasm: &str) -> Rig {
    let env = Env::default();
    env.mock_all_auths();
    env.ledger().set_timestamp(NOW);
    let admin = Address::generate(&env);
    let reference = Address::generate(&env);
    let oracle_id = env.register(ControlledMockOracle, ());
    let oracle = ControlledMockOracleClient::new(&env, &oracle_id);
    oracle.init(&admin, &reference);
    oracle.set_price(&PRICE, &NOW);
    let sac = env.register_stellar_asset_contract_v2(Address::generate(&env));
    let id = env.register(wasm(start_wasm).as_slice(), ());
    let client = KaratBidClient::new(&env, &id);
    client.init(&admin, &oracle_id, &reference, &sac.address(), &43_200, &pq_key(&env));
    Rig {
        pay: token::Client::new(&env, &sac.address()),
        pay_admin: token::StellarAssetClient::new(&env, &sac.address()),
        seller: Address::generate(&env),
        buyer: Address::generate(&env),
        env,
        id,
        client,
        oracle,
    }
}

/// Propose `var` through the delayed-admin path and execute at the eta.
fn upgrade_to(r: &Rig, var: &str) -> u64 {
    let hash = r
        .env
        .deployer()
        .upload_contract_wasm(Bytes::from_slice(&r.env, &wasm(var)));
    let eta = r.client.propose_upgrade(&hash, &pq_sign(&r.env, &r.client.address, &hash, r.client.upgrade_nonce()));
    assert_eq!(eta, r.env.ledger().timestamp() + UPGRADE_DELAY_SECS);
    r.env.ledger().set_timestamp(eta);
    r.client.execute_upgrade();
    eta
}

fn seed_one(r: &Rig) -> (u64, u64) {
    let lot = r.client.create_lot(
        &r.seller,
        &vec![&r.env, BatchInput { karat: 18, gross_mg: 100_000 }],
        &(7 * DAY),
    );
    let offer = r.client.place_offer(
        &r.buyer, &lot, &0, &9_200, &500_000_000, &0, &0, &(NOW + 6 * DAY),
    );
    r.client.accept_offer(&r.seller, &offer);
    r.pay_admin.mint(&r.buyer, &100_000_000_000);
    (lot, offer)
}

#[test]
fn naive_layout_changes_trap_instead_of_defaulting() {
    // A field added to Lot and a field renamed, one fresh contract each.
    // The question is whether old state reads back silently wrong
    // (defaulted) or refuses; the answer is read off the real WASM.
    for var in ["KARATBID_ADDED_WASM", "KARATBID_RENAMED_WASM"] {
        let r = rig("KARATBID_V1_WASM");
        let (lot, offer) = seed_one(&r);
        let (cfg, offer_before) = (r.client.config(), r.client.get_offer(&offer));
        upgrade_to(&r, var);
        assert_eq!(r.client.schema_version(), 2, "{var}: code did not change");
        // Unchanged layouts still read exact: config and the offer record.
        assert_eq!(r.client.config(), cfg, "{var}");
        assert_eq!(r.client.get_offer(&offer), offer_before, "{var}");
        // The changed record does not decode at all -- a host trap, never
        // a named error and never a silently defaulted value. Every path
        // that touches a lot is down, settlement of the accepted offer
        // included, so the seller cannot be paid under this code.
        let got = r.client.try_get_lot(&lot);
        std::println!("{var} try_get_lot = {got:?}");
        assert!(matches!(got, Err(Err(_))), "{var}: old lot decoded: {got:?}");
        assert!(matches!(r.client.try_best_offer(&lot, &0), Err(Err(_))), "{var}");
        assert!(matches!(r.client.try_settle(&offer), Err(Err(_))), "{var}");
        assert_eq!(r.pay.balance(&r.seller), 0, "{var}: money moved");
    }
}

#[test]
fn removed_field_reads_through_then_loses_it_on_the_next_write() {
    // Removing Lot.created_at is the quiet direction: the extra stored
    // key is ignored, so the lot reads and works -- and the first write
    // under the new code drops the field for good. Going back to v1
    // through the same delayed path then traps on the rewritten record.
    // A removed field is data loss with no error anywhere, which is why
    // it needs a migration decision, not just a smaller struct.
    let r = rig("KARATBID_V1_WASM");
    let lot = r.client.create_lot(
        &r.seller,
        &vec![&r.env, BatchInput { karat: 18, gross_mg: 100_000 }],
        &(7 * DAY),
    );
    let offer = r.client.place_offer(
        &r.buyer, &lot, &0, &9_200, &0, &0, &0, &(NOW + 6 * DAY),
    );
    upgrade_to(&r, "KARATBID_REMOVED_WASM");
    assert_eq!(r.client.schema_version(), 2);
    assert_eq!(r.client.try_best_offer(&lot, &0), Ok(Ok(offer)));
    assert_eq!(r.client.try_cancel_lot(&r.seller, &lot), Ok(Ok(())));
    upgrade_to(&r, "KARATBID_V1_WASM");
    assert_eq!(r.client.schema_version(), 1);
    assert!(matches!(r.client.try_get_lot(&lot), Err(Err(_))), "created_at survived its removal");
}

#[test]
fn retyped_field_reads_exact_but_settlement_traps() {
    // Batch.karat u32 -> u64, the deceptive one: the stored record reads
    // back exact under the retyped code on this local host, so a read-only
    // check would call the upgrade safe -- yet settling the accepted
    // offer traps and no money moves. The failed call rolls back whole,
    // and v1 code reads the untouched record exact again. Only this
    // widening, this value, and this host are measured; no other retype
    // is claimed safe or unsafe from it.
    let r = rig("KARATBID_V1_WASM");
    let (lot, offer) = seed_one(&r);
    let lot_before = r.client.get_lot(&lot);
    upgrade_to(&r, "KARATBID_RETYPED_WASM");
    assert_eq!(r.client.schema_version(), 2);
    assert_eq!(r.client.get_lot(&lot), lot_before);
    assert!(matches!(r.client.try_settle(&offer), Err(Err(_))), "retyped settle went through");
    assert_eq!(r.pay.balance(&r.seller), 0);
    upgrade_to(&r, "KARATBID_V1_WASM");
    assert_eq!(r.client.get_lot(&lot), lot_before);
}

#[test]
fn migrating_upgrade_preserves_state_exact_and_gates_until_run() {
    let r = rig("KARATBID_V1_WASM");
    // 8 lots (one accepted, one cancelled, rest plain), 3 offers.
    let lot1 = r.client.create_lot(
        &r.seller,
        &vec![
            &r.env,
            BatchInput { karat: 18, gross_mg: 100_000 },
            BatchInput { karat: 14, gross_mg: 50_000 },
        ],
        &(7 * DAY),
    );
    let mut lot_ids = std::vec![lot1];
    for _ in 0..7 {
        lot_ids.push(r.client.create_lot(
            &r.seller,
            &vec![&r.env, BatchInput { karat: 10, gross_mg: 25_000 }],
            &(7 * DAY),
        ));
    }
    let offer1 = r.client.place_offer(
        &r.buyer, &lot1, &0, &9_200, &500_000_000, &0, &0, &(NOW + 6 * DAY),
    );
    let offer2 =
        r.client.place_offer(&r.buyer, &lot1, &1, &9_000, &0, &1_000_000, &0, &(NOW + 6 * DAY));
    let offer3 = r.client.place_offer(
        &r.buyer, &lot_ids[2], &0, &8_500, &0, &0, &2_000_000, &(NOW + 6 * DAY),
    );
    r.client.accept_offer(&r.seller, &offer1);
    r.client.cancel_lot(&r.seller, &lot_ids[1]);
    r.pay_admin.mint(&r.buyer, &100_000_000_000);
    let lots_before: std::vec::Vec<_> = lot_ids.iter().map(|i| r.client.get_lot(i)).collect();
    let offers_before: std::vec::Vec<_> =
        [offer1, offer2, offer3].iter().map(|i| r.client.get_offer(i)).collect();
    let cfg = r.client.config();
    assert_eq!(offers_before[0].net, 79_362_454_476);

    // Early: while v1 code still stands -- even with the upgrade proposed
    // and one second left -- there is no migrate to call, and executing
    // early is refused by name. The delay governs the migration too.
    let hash = r
        .env
        .deployer()
        .upload_contract_wasm(Bytes::from_slice(&r.env, &wasm("KARATBID_MIGRATING_WASM")));
    let eta = r.client.propose_upgrade(&hash, &pq_sign(&r.env, &r.client.address, &hash, r.client.upgrade_nonce()));
    r.env.ledger().set_timestamp(eta - 1);
    let early = r.env.try_invoke_contract::<(), Error>(
        &r.id,
        &Symbol::new(&r.env, "migrate"),
        vec![&r.env],
    );
    assert!(early.is_err(), "migrate callable before the upgrade: {early:?}");
    assert_eq!(r.client.try_execute_upgrade(), Err(Ok(Error::UpgradeTooEarly)));
    r.env.ledger().set_timestamp(eta);
    r.client.execute_upgrade();
    let v2 = V2Client::new(&r.env, &r.id);
    assert_eq!(r.client.schema_version(), 2);
    assert_eq!(v2.stored_schema(), None, "schema 1 stored a marker it never had");

    // Until migration runs, lot/offer paths name the pending migration
    // instead of trapping, and no new-layout lot can mix into old state.
    // Config stays readable so the admin is never locked out.
    assert_eq!(r.client.config(), cfg);
    assert_eq!(v2.try_get_lot(&lot1), Err(Ok(Error2::MigrationPending)));
    assert_eq!(v2.try_get_offer(&offer1), Err(Ok(Error2::MigrationPending)));
    assert_eq!(
        v2.try_create_lot(&r.seller, &vec![&r.env, BatchInput { karat: 18, gross_mg: 1_000 }], &DAY),
        Err(Ok(Error2::MigrationPending))
    );

    // Unauthorised: no authorisation at all must not migrate.
    r.env.set_auths(&[]);
    assert!(v2.try_migrate().is_err(), "unauthorised migration ran");
    r.env.mock_all_auths();
    assert_eq!(v2.stored_schema(), None);

    v2.migrate();
    assert_eq!(v2.stored_schema(), Some(2));
    // Re-run refused by name, state untouched by the refusal.
    assert_eq!(v2.try_migrate(), Err(Ok(Error2::AlreadyMigrated)));

    // Every old field exact; new fields 0 = not recorded, including the
    // lot cancelled under schema 1 (its time is unknown, not invented).
    for (id, old) in lot_ids.iter().zip(&lots_before) {
        let n = v2.get_lot(id);
        assert_eq!(n.seller, old.seller);
        assert_eq!(n.payout, old.payout);
        assert_eq!(n.payout_id, old.payout_id);
        assert_eq!(n.payout_strkey, old.payout_strkey);
        assert_eq!(n.snapshot_price_raw, old.snapshot_price_raw);
        assert_eq!(n.snapshot_timestamp, old.snapshot_timestamp);
        assert_eq!(n.created_at, old.created_at);
        assert_eq!(n.expires_at, old.expires_at);
        assert_eq!(n.cancelled, old.cancelled);
        assert_eq!(n.cancelled_at, 0);
        assert_eq!(n.batches, old.batches);
    }
    for (id, old) in [offer1, offer2, offer3].iter().zip(&offers_before) {
        let n = v2.get_offer(id);
        assert_eq!(
            (n.lot_id, n.batch_index, n.payout_bps, n.refining, n.handling, n.assay, n.net, n.expires_at, n.status),
            (old.lot_id, old.batch_index, old.payout_bps, old.refining, old.handling, old.assay, old.net, old.expires_at, old.status)
        );
        assert_eq!(n.buyer, old.buyer);
        assert_eq!(n.settled_at, 0);
    }

    // The pre-upgrade accepted offer settles after migration, exact net,
    // and schema 2 records when. Counters continue, never reuse an id,
    // and a fresh cancellation records its time.
    assert_eq!(v2.settle(&offer1), 79_362_454_476);
    assert_eq!(r.pay.balance(&r.seller), 79_362_454_476);
    assert_eq!(v2.get_offer(&offer1).settled_at, eta);
    assert_eq!(v2.get_lot(&lot1).batches.get(0).unwrap().status, BatchStatus::Sold);
    r.oracle.set_price(&PRICE, &eta);
    let lot9 = v2.create_lot(&r.seller, &vec![&r.env, BatchInput { karat: 22, gross_mg: 10_000 }], &DAY);
    assert_eq!(lot9, 9);
    assert_eq!(r.client.place_offer(&r.buyer, &lot9, &0, &9_000, &0, &0, &0, &(eta + DAY)), 4);
    v2.cancel_lot(&r.seller, &lot_ids[3]);
    assert_eq!(v2.get_lot(&lot_ids[3]).cancelled_at, eta);
}

#[test]
fn migration_fault_rolls_back_whole_and_skips_nothing() {
    let r = rig("KARATBID_V1_WASM");
    let (lot1, _offer) = seed_one(&r);
    let lot2 = r.client.create_lot(
        &r.seller,
        &vec![&r.env, BatchInput { karat: 14, gross_mg: 50_000 }],
        &(7 * DAY),
    );
    let lot2_before = r.client.get_lot(&lot2);
    // Plant: a record the counters name is gone (archived past restore,
    // or any other loss). Key shape is the contracttype enum encoding.
    r.env.as_contract(&r.id, || {
        r.env.storage().persistent().remove(&(symbol_short!("Lot"), lot2))
    });
    assert_eq!(r.client.try_get_lot(&lot2), Err(Ok(Error::LotNotFound)), "plant did not remove the lot");

    upgrade_to(&r, "KARATBID_MIGRATING_WASM");
    let v2 = V2Client::new(&r.env, &r.id);
    assert_eq!(v2.try_migrate(), Err(Ok(Error2::MigrationRecordMissing)));
    assert_eq!(v2.stored_schema(), None, "marker written on a failed migration");
    // Rollback whole: lot 1 was rewritten before the fault was met, yet
    // its stored map still has no schema-2 field.
    let raw: Map<Symbol, Val> = r.env.as_contract(&r.id, || {
        r.env.storage().persistent().get(&(symbol_short!("Lot"), lot1)).unwrap()
    });
    assert!(!raw.contains_key(Symbol::new(&r.env, "cancelled_at")), "half-migrated lot survived");

    // Restore the record and the same migration runs clean, exact.
    r.env.as_contract(&r.id, || {
        r.env.storage().persistent().set(&(symbol_short!("Lot"), lot2), &lot2_before)
    });
    v2.migrate();
    assert_eq!(v2.stored_schema(), Some(2));
    assert_eq!(v2.get_lot(&lot2).created_at, lot2_before.created_at);
    assert_eq!(v2.get_lot(&lot2).batches, lot2_before.batches);
}

#[test]
fn fresh_schema2_install_is_not_stuck_pending() {
    let r = rig("KARATBID_MIGRATING_WASM");
    let v2 = V2Client::new(&r.env, &r.id);
    assert_eq!(v2.stored_schema(), Some(2));
    assert_eq!(v2.try_migrate(), Err(Ok(Error2::AlreadyMigrated)));
    let lot = v2.create_lot(&r.seller, &vec![&r.env, BatchInput { karat: 18, gross_mg: 100_000 }], &DAY);
    assert_eq!(lot, 1);
    assert_eq!(v2.get_lot(&lot).cancelled_at, 0);
}

#[test]
fn w_payout_survives_a_failed_migration_then_settles_after_it() {
    // A non-default muxed W payout through the whole path: a failed
    // migration leaves its record and the counters exactly as schema 1
    // wrote them, and the repaired migration carries payout, id,
    // strkey, list membership, nonce and pending state into settlement.
    use soroban_sdk::{testutils::MuxedAddress as _, MuxedAddress};
    let r = rig("KARATBID_V1_WASM");
    let payout = Address::generate(&r.env);
    let w = MuxedAddress::new(&payout, 424_242);
    let lot_id = r.client.create_lot_with_payout(
        &r.seller, &w,
        &vec![&r.env, BatchInput { karat: 18, gross_mg: 100_000 },
              BatchInput { karat: 14, gross_mg: 50_000 }],
        &(7 * DAY),
    );
    let plain = r.client.create_lot(
        &r.seller, &vec![&r.env, BatchInput { karat: 10, gross_mg: 25_000 }], &(7 * DAY));
    let buyer_b = Address::generate(&r.env);
    let o1 = r.client.place_offer(&r.buyer, &lot_id, &0, &9_200, &500_000_000, &0, &0, &(NOW + 6 * DAY));
    let o2 = r.client.place_offer(&buyer_b, &lot_id, &0, &9_500, &5_000_000_000, &0, &0, &(NOW + 6 * DAY));
    let o3 = r.client.place_offer(&r.buyer, &lot_id, &1, &9_000, &0, &0, &0, &(NOW + 6 * DAY));
    r.client.accept_offer(&r.seller, &o1);
    r.pay_admin.mint(&r.buyer, &100_000_000_000);
    let (lot_before, plain_before) = (r.client.get_lot(&lot_id), r.client.get_lot(&plain));
    let lists_before = (r.client.batch_offers(&lot_id, &0), r.client.batch_offers(&lot_id, &1));
    assert_eq!(lists_before.0, vec![&r.env, o1, o2]);
    assert_eq!(lists_before.1, vec![&r.env, o3]);
    assert_eq!(lot_before.payout_id, Some(424_242));

    // Plant the missing record the counters name, then upgrade.
    r.env.as_contract(&r.id, || {
        r.env.storage().persistent().remove(&(symbol_short!("Lot"), plain))
    });
    let eta = upgrade_to(&r, "KARATBID_MIGRATING_WASM");
    let v2 = V2Client::new(&r.env, &r.id);
    assert_eq!(r.client.upgrade_nonce(), 1);
    assert!(r.client.pending_upgrade().is_none());
    assert_eq!(v2.try_migrate(), Err(Ok(Error2::MigrationRecordMissing)));
    // Failed whole: no marker, the W record still has no schema-2
    // field and still carries its payout keys, nonce and pending
    // state unchanged, and no money moved.
    assert_eq!(v2.stored_schema(), None);
    let raw: Map<Symbol, Val> = r.env.as_contract(&r.id, || {
        r.env.storage().persistent().get(&(symbol_short!("Lot"), lot_id)).unwrap()
    });
    assert!(!raw.contains_key(Symbol::new(&r.env, "cancelled_at")));
    assert!(raw.contains_key(Symbol::new(&r.env, "payout_id")));
    assert!(raw.contains_key(Symbol::new(&r.env, "payout_strkey")));
    assert_eq!(r.client.upgrade_nonce(), 1);
    assert!(r.client.pending_upgrade().is_none());
    assert_eq!(r.pay.balance(&payout), 0);

    // Restore the record; the same migration now runs clean.
    r.env.as_contract(&r.id, || {
        r.env.storage().persistent().set(&(symbol_short!("Lot"), plain), &plain_before)
    });
    v2.migrate();
    assert_eq!(v2.stored_schema(), Some(2));
    let n = v2.get_lot(&lot_id);
    assert_eq!(n.seller, lot_before.seller);
    assert_eq!(n.payout, payout);
    assert_eq!(n.payout_id, Some(424_242));
    assert_eq!(n.payout_strkey, w.to_strkey());
    assert_eq!(n.batches, lot_before.batches);
    assert_eq!(n.cancelled_at, 0);
    assert_eq!(
        (r.client.batch_offers(&lot_id, &0), r.client.batch_offers(&lot_id, &1)),
        lists_before,
        "list membership or order changed in migration"
    );
    assert_eq!(r.client.upgrade_nonce(), 1);
    // Settlement after migration pays the W destination exact.
    assert_eq!(v2.settle(&o1), 79_362_454_476);
    assert_eq!(r.pay.balance(&payout), 79_362_454_476);
    assert_eq!(r.pay.balance(&r.seller), 0);
    assert_eq!(r.pay.balance(&r.id), 0);
    assert_eq!(v2.get_offer(&o1).settled_at, eta);
    assert_eq!(v2.get_lot(&lot_id).batches.get(0).unwrap().status, BatchStatus::Sold);
}
