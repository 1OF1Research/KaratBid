//! Real-WASM upgrade proof, local Soroban test environment only.
//!
//! v1 is this repository's KaratBid WASM, built by `stellar contract build`.
//! v2 is a test-only build of the same source with SCHEMA_VERSION 1 -> 2
//! (see run.sh), so a changed `schema_version()` can only mean the code
//! under the same contract address really was replaced. The oracle is the
//! labelled controlled mock; all figures are synthetic.
//!
//! Bound, named plainly: this proves same-storage-layout WASM replacement
//! through the contract's own delayed admin-plus-ML-DSA path, with state preserved.
//! KaratBid has no migration function and `schema_version` is a code
//! constant, not stored state, so a future layout-changing upgrade is NOT
//! proven here and would need its own migration and its own test before
//! anyone proposed it. Nothing here touches a network, wallet, or chain.

use controlled_mock_oracle::{ControlledMockOracle, ControlledMockOracleClient};
use karatbid::{BatchInput, BatchStatus, Error, KaratBidClient, OfferStatus, UPGRADE_DELAY_SECS};
use soroban_sdk::{
    testutils::{Address as _, Ledger as _},
    token, vec, Address, Bytes, BytesN, Env,
};

const NOW: u64 = 1_000_000;
// Synthetic ML-DSA-44 test seed only; deployment keys live outside the repo.
const PQ_SEED: [u8; 32] = [7u8; 32];
fn pq_key(env: &Env) -> BytesN<1312> { BytesN::from_array(env, &karatbid_upgrade_signer::verifying_key(&PQ_SEED)) }
fn pq_sign(env: &Env, contract: &Address, hash: &BytesN<32>, nonce: u64) -> BytesN<2420> {
    let b = contract.to_string().to_bytes();
    let mut v = std::vec![0u8; b.len() as usize]; b.copy_into_slice(&mut v);
    BytesN::from_array(env, &karatbid_upgrade_signer::sign(&PQ_SEED, &String::from_utf8(v).unwrap(), &hash.to_array(), nonce))
}

const PRICE: i128 = 360_000_000_000; // synthetic $3,600.00000000 per token
const DAY: u64 = 86_400;

fn wasm(var: &str) -> Vec<u8> {
    let path = std::env::var(var).unwrap_or_else(|_| panic!("{var} not set; run via run.sh"));
    let bytes = std::fs::read(&path).unwrap_or_else(|e| panic!("read {path}: {e}"));
    assert!(bytes.len() > 1_000, "{var} is implausibly small");
    bytes
}

struct Rig {
    env: Env,
    client: KaratBidClient<'static>,
    oracle: ControlledMockOracleClient<'static>,
    pay: token::Client<'static>,
    pay_admin: token::StellarAssetClient<'static>,
    admin: Address,
    seller: Address,
    buyer: Address,
}

fn rig() -> Rig {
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
    // The contract under test is the built WASM, never the native Rust type.
    let id = env.register(wasm("KARATBID_V1_WASM").as_slice(), ());
    let client = KaratBidClient::new(&env, &id);
    client.init(&admin, &oracle_id, &reference, &sac.address(), &43_200, &pq_key(&env));
    Rig {
        pay: token::Client::new(&env, &sac.address()),
        pay_admin: token::StellarAssetClient::new(&env, &sac.address()),
        seller: Address::generate(&env),
        buyer: Address::generate(&env),
        env,
        client,
        oracle,
        admin,
    }
}

#[test]
fn real_wasm_upgrade_preserves_state_and_settles_after() {
    let r = rig();
    assert_eq!(r.client.schema_version(), 1);
    let lot_id = r.client.create_lot(
        &r.seller,
        &vec![&r.env, BatchInput { karat: 18, gross_mg: 100_000 }],
        &(3 * DAY),
    );
    let offer_id = r.client.place_offer(
        &r.buyer, &lot_id, &0, &9_200, &500_000_000, &0, &0, &(NOW + 3 * DAY),
    );
    r.client.accept_offer(&r.seller, &offer_id);
    r.pay_admin.mint(&r.buyer, &100_000_000_000);
    let (cfg, lot, offer) = (r.client.config(), r.client.get_lot(&lot_id), r.client.get_offer(&offer_id));
    assert_eq!(offer.net, 79_362_454_476);

    let v2 = r.env.deployer().upload_contract_wasm(Bytes::from_slice(&r.env, &wasm("KARATBID_V2_WASM")));

    // Plant: no authorisation at all must not propose an upgrade.
    r.env.set_auths(&[]);
    assert!(r.client.try_propose_upgrade(&v2, &pq_sign(&r.env, &r.client.address, &v2, 0)).is_err(), "unauthorised propose succeeded");
    r.env.mock_all_auths();
    assert!(r.client.pending_upgrade().is_none());

    let eta = r.client.propose_upgrade(&v2, &pq_sign(&r.env, &r.client.address, &v2, r.client.upgrade_nonce()));
    assert_eq!(eta, NOW + UPGRADE_DELAY_SECS);
    // Plant: one second early is still early, on the real WASM.
    r.env.ledger().set_timestamp(eta - 1);
    assert_eq!(r.client.try_execute_upgrade(), Err(Ok(Error::UpgradeTooEarly)));
    assert_eq!(r.client.schema_version(), 1);

    r.env.ledger().set_timestamp(eta);
    r.client.execute_upgrade();
    assert_eq!(r.client.schema_version(), 2, "code under the address did not change");
    assert!(r.client.pending_upgrade().is_none());
    assert_eq!(r.client.try_execute_upgrade(), Err(Ok(Error::NoUpgradeProposed)));

    // Every stored record reads back byte-for-byte as the same values.
    assert_eq!(r.client.config(), cfg);
    assert_eq!(r.client.get_lot(&lot_id), lot);
    assert_eq!(r.client.get_offer(&offer_id), offer);

    // The accepted offer from before the upgrade settles after it, exact net.
    assert_eq!(r.client.settle(&offer_id), 79_362_454_476);
    assert_eq!(r.pay.balance(&r.seller), 79_362_454_476);
    assert_eq!(r.client.get_lot(&lot_id).batches.get(0).unwrap().status, BatchStatus::Sold);
    assert_eq!(r.client.get_offer(&offer_id).status, OfferStatus::Settled);

    // Counters survived too: the next lot and offer are 2, never a reused 1.
    r.oracle.set_price(&PRICE, &eta);
    let lot2 = r.client.create_lot(
        &r.seller,
        &vec![&r.env, BatchInput { karat: 14, gross_mg: 50_000 }],
        &DAY,
    );
    assert_eq!(lot2, 2);
    assert_eq!(
        r.client.place_offer(&r.buyer, &lot2, &0, &9_000, &0, &0, &0, &(eta + DAY)),
        2
    );
    let _ = &r.admin;
}

#[test]
fn replacement_resets_the_delay_and_a_bogus_hash_cannot_upgrade() {
    let r = rig();
    let v2 = r.env.deployer().upload_contract_wasm(Bytes::from_slice(&r.env, &wasm("KARATBID_V2_WASM")));
    let eta = r.client.propose_upgrade(&v2, &pq_sign(&r.env, &r.client.address, &v2, r.client.upgrade_nonce()));

    // Plant: re-proposing near the old eta must not inherit the old delay.
    r.env.ledger().set_timestamp(eta - 60);
    let eta2 = r.client.propose_upgrade(&v2, &pq_sign(&r.env, &r.client.address, &v2, r.client.upgrade_nonce()));
    assert_eq!(eta2, eta - 60 + UPGRADE_DELAY_SECS);
    r.env.ledger().set_timestamp(eta);
    assert_eq!(r.client.try_execute_upgrade(), Err(Ok(Error::UpgradeTooEarly)));
    assert_eq!(r.client.schema_version(), 1);
    r.client.cancel_upgrade();

    // Plant: a hash nobody uploaded cannot become the contract, however
    // long the admin waits, and the failed call changes no code.
    let bogus = BytesN::from_array(&r.env, &[9u8; 32]);
    let eta3 = r.client.propose_upgrade(&bogus, &pq_sign(&r.env, &r.client.address, &bogus, r.client.upgrade_nonce()));
    r.env.ledger().set_timestamp(eta3 + DAY);
    assert!(r.client.try_execute_upgrade().is_err(), "bogus hash upgraded the contract");
    assert_eq!(r.client.schema_version(), 1);
    // The failed call rolled back whole, proposal included, so the admin
    // can still cancel it rather than finding state half-applied.
    assert!(r.client.pending_upgrade().is_some());
    r.client.cancel_upgrade();
    assert!(r.client.pending_upgrade().is_none());
}

#[test]
fn w_payout_lists_nonce_and_pending_survive_and_settle_after() {
    // The state the same-layout proof first carried was a plain seller
    // lot. This one carries a non-default muxed W payout, offer-list
    // membership, the upgrade nonce and pending state through the
    // replacement, then settles to the W destination under v2.
    use soroban_sdk::{testutils::MuxedAddress as _, MuxedAddress};
    let r = rig();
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
    let o4 = r.client.place_offer(&r.buyer, &plain, &0, &9_000, &0, &0, &0, &(NOW + 6 * DAY));
    r.client.withdraw_offer(&buyer_b, &o2);
    r.client.accept_offer(&r.seller, &o1);
    r.pay_admin.mint(&r.buyer, &100_000_000_000);
    let lot_before = r.client.get_lot(&lot_id);
    assert_eq!(lot_before.payout, payout);
    assert_eq!(lot_before.payout_id, Some(424_242));
    assert_eq!(lot_before.payout_strkey, w.to_strkey());
    let lists_before = (
        r.client.batch_offers(&lot_id, &0),
        r.client.batch_offers(&lot_id, &1),
        r.client.batch_offers(&plain, &0),
    );
    assert_eq!(lists_before.0, vec![&r.env, o1, o2]);
    assert_eq!(lists_before.1, vec![&r.env, o3]);
    assert_eq!(lists_before.2, vec![&r.env, o4]);
    assert_eq!(r.client.upgrade_nonce(), 0);
    assert!(r.client.pending_upgrade().is_none());

    let v2 = r.env.deployer().upload_contract_wasm(Bytes::from_slice(&r.env, &wasm("KARATBID_V2_WASM")));
    let eta = r.client.propose_upgrade(&v2, &pq_sign(&r.env, &r.client.address, &v2, 0));
    let pending = r.client.pending_upgrade();
    assert_eq!(pending.as_ref().map(|p| p.eta), Some(eta));
    assert_eq!(r.client.upgrade_nonce(), 1);
    r.env.ledger().set_timestamp(eta);
    r.client.execute_upgrade();
    assert_eq!(r.client.schema_version(), 2);
    assert!(r.client.pending_upgrade().is_none(), "mature proposal not consumed");
    assert_eq!(r.client.upgrade_nonce(), 1, "nonce reset by replacement");

    // Whole records and list membership, order included.
    assert_eq!(r.client.get_lot(&lot_id), lot_before);
    assert_eq!(
        (r.client.batch_offers(&lot_id, &0), r.client.batch_offers(&lot_id, &1),
         r.client.batch_offers(&plain, &0)),
        lists_before
    );
    assert_eq!(r.client.get_offer(&o2).status, OfferStatus::Withdrawn);
    // The W lot settles under the new code to the payout contract,
    // never the seller and never KaratBid.
    assert_eq!(r.client.settle(&o1), 79_362_454_476);
    assert_eq!(r.pay.balance(&payout), 79_362_454_476);
    assert_eq!(r.pay.balance(&r.seller), 0);
    assert_eq!(r.pay.balance(&r.client.address), 0);
    assert_eq!(r.client.get_lot(&lot_id).batches.get(0).unwrap().status, BatchStatus::Sold);
    // A fresh proposal under v2 spends the next nonce, never the old one.
    let eta2 = r.client.propose_upgrade(&v2, &pq_sign(&r.env, &r.client.address, &v2, 1));
    assert_eq!(r.client.pending_upgrade().map(|p| p.eta), Some(eta2));
    assert_eq!(r.client.upgrade_nonce(), 2);
    r.client.cancel_upgrade();
    assert!(r.client.pending_upgrade().is_none());
}

#[test]
fn real_wasm_settle_costs_measured() {
    // The contract under test is the built WASM and the settlement
    // asset is the built-in SAC, so VM execution is in these figures,
    // unlike the native table in contracts/karatbid/src/test.rs.
    // Bounds, plainly: local host simulation with mock-all
    // authorisation. Network signatures, footprint declaration and
    // transaction size are not modelled, and the SDK resource
    // estimate says the same about itself. No chain size is claimed.
    // Measured 2026-12-16, locked tree, Stellar CLI 30.0.1 WASM:
    //   n=1 default cpu 1,442,476 res 1,299,325 insn, 6 writes, 1,772 B
    //   n=2 default cpu 2,258,654 res 2,075,447, 9 writes, 2,560 B
    //   n=4 default cpu 4,064,089 res 3,801,700, 15 writes, 4,136 B
    //   n=7 default cpu 7,324,396 res 6,941,577, 24 writes, 6,500 B
    //   n=8 unlimited cpu 8,407,589 res 7,985,041, 27 writes, 7,288 B
    //   n=16 unlimited cpu 20,221,142 mem 5,495,679 res 19,475,525
    //     insn, 51 writes, 13,592 write bytes, 3,776 event bytes
    // Sizes actually tested in this shipped file, no more: 1, 2, 4 and
    // 7 under the untouched SDK default (100M CPU, 40 MiB), 8 and 16
    // with limits removed. No size is run under the default here to a
    // failure, and sizes 3, 5, 6 and 9 to 15 are not run at all, so
    // seven is the largest default size demonstrated in this harness,
    // never a proven ceiling, and this loop shows no default failure at
    // 8, 16 or any size between. The native table's size-16 default
    // stop is an SDK harness panic, a different thing from a contract
    // error returned by a transaction (checked below on the real WASM);
    // no network size is read off either. Entry counts exact, costs on
    // loose regression rails.
    let rows = [
        (1u32, false, 6u32, 3_000_000u64), (2, false, 9, 5_000_000),
        (4, false, 15, 9_000_000), (7, false, 24, 15_000_000),
        (8, true, 27, 17_000_000), (16, true, 51, 41_000_000),
    ];
    assert_eq!(
        rows.map(|(n, unlimited, _, _)| (n, unlimited)),
        [(1, false), (2, false), (4, false), (7, false), (8, true), (16, true)],
        "real-WASM sizes actually tested, with their budget"
    );
    std::println!("wasm settle sizes actually tested: default [1, 2, 4, 7], \
                   unlimited [8, 16], no default failure size in this file");
    for (n, unlimited, writes, cpu_rail) in rows {
        let r = rig();
        let mut batches = vec![&r.env];
        for _ in 0..n {
            batches.push_back(BatchInput { karat: 18, gross_mg: 10_000 });
        }
        let id = r.client.create_lot(&r.seller, &batches, &DAY);
        let mut ids = vec![&r.env];
        let mut total = 0i128;
        for i in 0..n {
            let o = r.client.place_offer(&r.buyer, &id, &i, &9_000, &0, &0, &0, &(NOW + DAY));
            r.client.accept_offer(&r.seller, &o);
            total += r.client.get_offer(&o).net;
            ids.push_back(o);
        }
        r.pay_admin.mint(&r.buyer, &total);
        if unlimited {
            r.env.cost_estimate().budget().reset_unlimited();
        } else {
            r.env.cost_estimate().budget().reset_default();
        }
        assert_eq!(r.client.settle_many(&ids), total, "n={n}");
        let budget = r.env.cost_estimate().budget();
        let res = r.env.cost_estimate().resources();
        std::println!(
            "wasm settle n={n} unlimited={unlimited} cpu={} mem={} resources={res:?}",
            budget.cpu_instruction_cost(), budget.memory_bytes_cost()
        );
        assert_eq!(res.write_entries, writes, "n={n}");
        assert!(res.instructions > 0);
        assert!(budget.cpu_instruction_cost() < cpu_rail, "n={n} cpu past rail");
        if !unlimited {
            assert!(budget.cpu_instruction_cost() < 100_000_000);
            assert!(budget.memory_bytes_cost() < 40 * 1024 * 1024);
        }
    }

    // Full 64-offer list on the real WASM: ranking, then the pruning
    // place_offer that walks every stored record. Measured 2026-12-16:
    // best default cpu 6,022,537, 4,433,082 insn, 68 reads, no writes;
    // pruning default cpu 6,579,111, 4,987,815 insn, 71 reads, 4 writes.
    let r = rig();
    let id = r.client.create_lot(
        &r.seller, &vec![&r.env, BatchInput { karat: 18, gross_mg: 100_000 }], &DAY);
    for _ in 0..64 {
        r.client.place_offer(&r.buyer, &id, &0, &9_000, &0, &0, &0, &(NOW + 10));
    }
    r.env.cost_estimate().budget().reset_default();
    assert!(r.client.best_offer(&id, &0) > 0);
    std::println!(
        "wasm best 64 default cpu={} mem={} resources={:?}",
        r.env.cost_estimate().budget().cpu_instruction_cost(),
        r.env.cost_estimate().budget().memory_bytes_cost(),
        r.env.cost_estimate().resources()
    );
    assert_eq!(r.env.cost_estimate().resources().write_entries, 0);
    assert!(r.env.cost_estimate().budget().cpu_instruction_cost() < 13_000_000);
    r.env.ledger().set_timestamp(NOW + 10);
    r.env.cost_estimate().budget().reset_default();
    let fresh = r.client.place_offer(&r.buyer, &id, &0, &9_000, &0, &0, &0, &(NOW + DAY));
    std::println!(
        "wasm prune 64 default cpu={} mem={} resources={:?}",
        r.env.cost_estimate().budget().cpu_instruction_cost(),
        r.env.cost_estimate().budget().memory_bytes_cost(),
        r.env.cost_estimate().resources()
    );
    assert!(r.env.cost_estimate().budget().cpu_instruction_cost() < 14_000_000);
    assert_eq!(r.client.batch_offers(&id, &0), vec![&r.env, fresh]);

    // A transaction failure on the real WASM is a contract error returned
    // to the caller, not an SDK harness panic: empty and over-count
    // settle_many and a duplicate id come back named, state unmoved.
    assert_eq!(r.client.try_settle_many(&vec![&r.env]), Err(Ok(Error::BadSettleCount)));
    let mut seventeen = vec![&r.env];
    for i in 1..=17u64 { seventeen.push_back(i); }
    assert_eq!(r.client.try_settle_many(&seventeen), Err(Ok(Error::BadSettleCount)));
    assert_eq!(
        r.client.try_settle_many(&vec![&r.env, fresh, fresh]),
        Err(Ok(Error::DuplicateOfferInBatch))
    );
    assert_eq!(r.client.batch_offers(&id, &0), vec![&r.env, fresh]);
}
