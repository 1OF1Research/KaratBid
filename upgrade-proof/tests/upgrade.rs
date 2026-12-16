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
