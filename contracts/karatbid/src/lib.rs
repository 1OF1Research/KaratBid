//! KaratBid — transparent scrap-gold offers and direct settlement on Stellar.
//!
//! Built fresh for Stellar Hacks: Full Orbit, in-window from 2026-12-15.
//!
//! ## The benchmark, named exactly
//! The reference is the **USD price of one XAUM token** from a SEP-40 oracle
//! whose `base()` is USD and whose `decimals()` is 8 (RedStone on Stellar
//! mainnet at the time of writing). It is a per-token reference, **never spot
//! melt**: a token can trade at a premium or discount to the metal in it, and
//! this contract makes no spot claim. The token issuer defines one token as
//! one troy ounce of 99.99% LBMA gold; the contract's stated convention is
//! therefore:
//!
//! ```text
//! reference = floor( price_raw * gross_mg * karat * 10_000
//!                    / (24 * 311_034_768 * 10) )
//! ```
//!
//! where `price_raw` is USD-per-XAUM-token at 8 decimals, `gross_mg` is the
//! agreed gross weight in milligrams, `karat/24` is the fine fraction,
//! 31.1034768 g = 311_034_768 / 10_000 mg is one troy ounce, and the final
//! factor of 10 converts 8-decimal USD to the 7-decimal settlement asset.
//! Every party sees this convention in the source before bidding; offers are
//! a payout share of *this named reference*, minus itemised deductions.
//! Rounding is floor at each stated step, so the contract never invents a
//! fraction of a settlement unit.
//!
//! ## What the contract does not do
//! No escrow, no custody, no tokenised gold, no assay. Weight and karat are
//! what the parties agree; physical truth is theirs to check at handoff. A
//! bid is not guaranteed funds: settlement moves the settlement asset
//! directly buyer -> seller in the same transaction that marks the batch
//! sold, and if the buyer cannot pay, the whole transaction fails with no
//! partial state.

#![no_std]

use soroban_sdk::{
    contract, contractclient, contracterror, contractimpl, contracttype, symbol_short, token,
    Address, Bytes, BytesN, ContractExecutable, Env, MuxedAddress, String, Symbol, Vec,
};

pub const SCHEMA_VERSION: u32 = 1;
/// Oracle price scale this contract accepts (SEP-40 `decimals()`).
pub const ORACLE_DECIMALS: u32 = 8;
/// Settlement asset scale this contract accepts (e.g. a 7-decimal dollar SAC).
pub const SETTLEMENT_DECIMALS: u32 = 7;
/// $100,000 per token at 8 decimals: a sanity ceiling, not a market claim.
pub const MAX_PRICE_RAW: i128 = 10_000_000_000_000;
/// 10 kg per batch.
pub const MAX_GROSS_MG: u64 = 10_000_000;
pub const MAX_BATCHES: u32 = 16;
/// Bounds ranking work per batch so offer spam cannot make `best_offer`
/// uncallable, and a full batch cannot lock its sibling batches.
pub const MAX_OFFERS_PER_BATCH: u32 = 64;
pub const MAX_PAYOUT_BPS: u32 = 12_000;
pub const MIN_LOT_SECS: u64 = 3_600;
pub const MAX_LOT_SECS: u64 = 14 * 86_400;
pub const UPGRADE_DELAY_SECS: u64 = 86_400;
/// A feed timestamp slightly ahead of ledger time is clock skew; more is a fault.
pub const MAX_FUTURE_SKEW_SECS: u64 = 300;
/// Storage life in ledgers. A 14-day lot needs 241,920 ledgers at a nominal
/// 5-second close, so 200,000 (the first value, plant-proved short
/// 2026-12-16) could archive a lot before it expired; 400,000 carries
/// margin for faster closes and reading the record after expiry.
pub const TTL_THRESHOLD: u32 = 300_000;
pub const TTL_EXTEND_TO: u32 = 400_000;
/// FIPS 204 context for CAP-0087 upgrade signatures (Protocol 30).
pub const UPGRADE_PQ_CONTEXT: &[u8] = b"karatbid-upgrade-v1";

// ---------- SEP-40 oracle surface (only what KaratBid reads) ----------

#[contracttype]
#[derive(Clone, Debug, PartialEq)]
pub enum Sep40Asset {
    Stellar(Address),
    Other(Symbol),
}

#[contracttype]
#[derive(Clone, Debug, PartialEq)]
pub struct Sep40PriceData {
    pub price: i128,
    pub timestamp: u64,
}

#[contractclient(name = "OracleClient")]
pub trait Sep40Oracle {
    fn base(env: Env) -> Sep40Asset;
    fn decimals(env: Env) -> u32;
    fn lastprice(env: Env, asset: Sep40Asset) -> Option<Sep40PriceData>;
}

// ---------- types ----------

#[contracterror]
#[derive(Clone, Copy, Debug, PartialEq)]
#[repr(u32)]
pub enum Error {
    AlreadyInitialised = 1,
    NotInitialised = 2,
    OracleBaseNotUsd = 3,
    OracleDecimalsWrong = 4,
    SettlementDecimalsWrong = 5,
    BadMaxAge = 6,
    FeedMissing = 7,
    FeedStale = 8,
    FeedFromFuture = 9,
    PriceOutOfRange = 10,
    BadBatchCount = 11,
    UnsupportedKarat = 12,
    BadWeight = 13,
    BadLotDuration = 14,
    LotNotFound = 15,
    OfferNotFound = 16,
    LotClosed = 17,
    LotExpired = 18,
    BatchNotOpen = 19,
    BadBatchIndex = 20,
    BuyerIsSeller = 21,
    BadPayoutBps = 22,
    NegativeDeduction = 23,
    DeductionsPastValue = 24,
    BadOfferExpiry = 25,
    OfferNotLive = 26,
    OfferExpired = 27,
    OfferNotAccepted = 28,
    WrongParty = 29,
    LotHasCommittedBatch = 30,
    DuplicateOfferInBatch = 31,
    BadSettleCount = 32,
    NoUpgradeProposed = 33,
    UpgradeTooEarly = 34,
    Arithmetic = 35,
    OfferNotExpired = 36,
    TooManyOffers = 37,
    ReferenceZero = 38,
    SettlementShort = 39,
    PayoutIsContract = 40,
}

#[contracttype]
#[derive(Clone, Debug, PartialEq)]
pub struct Config {
    pub admin: Address,
    pub oracle: Address,
    /// The XAUM token contract, as the oracle's `assets()` returns it.
    pub reference_token: Address,
    pub settlement_token: Address,
    pub max_age_secs: u64,
    /// ML-DSA-44 verifying key (CAP-0087), fixed at init. There is no
    /// setter: a lost or compromised key cannot be rotated by this code,
    /// which is the named cost of having no rotation bypass.
    pub upgrade_pq_key: BytesN<1312>,
}

#[contracttype]
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct BatchInput {
    pub karat: u32,
    pub gross_mg: u64,
}

#[contracttype]
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum BatchStatus {
    Open,
    Accepted,
    Sold,
}

#[contracttype]
#[derive(Clone, Debug, PartialEq)]
pub struct Batch {
    pub karat: u32,
    pub gross_mg: u64,
    /// Named-reference value in settlement units, fixed at lot creation.
    pub reference: i128,
    pub status: BatchStatus,
    pub accepted_offer: u64, // 0 = none
}

#[contracttype]
#[derive(Clone, Debug, PartialEq)]
pub struct Lot {
    pub seller: Address,
    /// Underlying payout address (seller by default). A muxed W/M address
    /// cannot own contract data or appear in a data key (CAP-0084), so the
    /// lot stores the plain address, the optional 64-bit id, and the full
    /// strkey from which the exact destination is rebuilt at settlement.
    pub payout: Address,
    pub payout_id: Option<u64>,
    pub payout_strkey: String,
    /// USD per XAUM token at 8 decimals, snapshotted once for every offer.
    pub snapshot_price_raw: i128,
    pub snapshot_timestamp: u64,
    pub created_at: u64,
    pub expires_at: u64,
    pub cancelled: bool,
    pub batches: Vec<Batch>,
}

#[contracttype]
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum OfferStatus {
    Live,
    Withdrawn,
    Accepted,
    Settled,
    Lapsed,
}

#[contracttype]
#[derive(Clone, Debug, PartialEq)]
pub struct Offer {
    pub lot_id: u64,
    pub batch_index: u32,
    pub buyer: Address,
    pub payout_bps: u32,
    pub refining: i128,
    pub handling: i128,
    pub assay: i128,
    /// What the seller actually receives, in settlement units. Ranking key.
    pub net: i128,
    pub expires_at: u64,
    pub status: OfferStatus,
}

#[contracttype]
#[derive(Clone, Debug, PartialEq)]
pub struct UpgradeProposal {
    pub wasm_hash: BytesN<32>,
    pub eta: u64,
}

#[contracttype]
enum Key {
    Config,
    NextLot,
    NextOffer,
    Lot(u64),
    Offer(u64),
    BatchOffers(u64, u32),
    Upgrade,
    UpgradeNonce,
}

fn supported_karat(k: u32) -> bool {
    matches!(k, 8 | 9 | 10 | 14 | 18 | 22 | 24)
}

/// The named-reference value of one batch, in 7-decimal settlement units.
/// Pure and public so any judge can recompute a lot's numbers off-chain.
pub fn reference_value(price_raw: i128, karat: u32, gross_mg: u64) -> Result<i128, Error> {
    if price_raw <= 0 || price_raw > MAX_PRICE_RAW {
        return Err(Error::PriceOutOfRange);
    }
    if !supported_karat(karat) {
        return Err(Error::UnsupportedKarat);
    }
    if gross_mg == 0 || gross_mg > MAX_GROSS_MG {
        return Err(Error::BadWeight);
    }
    // Bounds above keep the numerator below ~2.4e28, far inside i128, and
    // every step is still checked so a widened bound fails closed, not wraps.
    let n = price_raw
        .checked_mul(gross_mg as i128)
        .and_then(|v| v.checked_mul(karat as i128))
        .and_then(|v| v.checked_mul(10_000))
        .ok_or(Error::Arithmetic)?;
    let d: i128 = 24 * 311_034_768 * 10;
    let value = n / d;
    // A positive-but-tiny feed price or batch can floor to zero; a lot
    // priced at zero could never take a positive-net offer, so refuse it
    // at creation instead of storing an unusable batch.
    if value == 0 {
        return Err(Error::ReferenceZero);
    }
    Ok(value)
}

#[contract]
pub struct KaratBid;

#[contractimpl]
impl KaratBid {
    /// One-time setup. Fails closed unless the oracle really quotes USD at
    /// 8 decimals and the settlement asset really has 7 — the pricing
    /// convention is only true for those scales.
    pub fn init(
        env: Env,
        admin: Address,
        oracle: Address,
        reference_token: Address,
        settlement_token: Address,
        max_age_secs: u64,
        upgrade_pq_key: BytesN<1312>,
    ) -> Result<(), Error> {
        admin.require_auth();
        if env.storage().instance().has(&Key::Config) {
            return Err(Error::AlreadyInitialised);
        }
        if !(60..=86_400).contains(&max_age_secs) {
            return Err(Error::BadMaxAge);
        }
        let o = OracleClient::new(&env, &oracle);
        if o.base() != Sep40Asset::Other(symbol_short!("USD")) {
            return Err(Error::OracleBaseNotUsd);
        }
        if o.decimals() != ORACLE_DECIMALS {
            return Err(Error::OracleDecimalsWrong);
        }
        if token::Client::new(&env, &settlement_token).decimals() != SETTLEMENT_DECIMALS {
            return Err(Error::SettlementDecimalsWrong);
        }
        let cfg = Config { admin, oracle, reference_token, settlement_token, max_age_secs, upgrade_pq_key };
        env.storage().instance().set(&Key::Config, &cfg);
        env.storage().instance().set(&Key::NextLot, &1u64);
        env.storage().instance().set(&Key::NextOffer, &1u64);
        env.storage().instance().set(&Key::UpgradeNonce, &0u64);
        env.storage().instance().extend_ttl(TTL_THRESHOLD, TTL_EXTEND_TO);
        Ok(())
    }

    pub fn config(env: Env) -> Result<Config, Error> {
        Self::cfg(&env)
    }

    pub fn schema_version() -> u32 {
        SCHEMA_VERSION
    }

    /// Public recompute of the pricing convention (see module docs).
    pub fn quote_reference(price_raw: i128, karat: u32, gross_mg: u64) -> Result<i128, Error> {
        reference_value(price_raw, karat, gross_mg)
    }

    /// Read the live per-token reference, with the same freshness rules a
    /// lot creation applies. Read-only; useful for interfaces and judges.
    pub fn live_reference(env: Env) -> Result<Sep40PriceData, Error> {
        let cfg = Self::cfg(&env)?;
        Self::fresh_price(&env, &cfg)
    }

    /// Open a lot: one shared snapshot, every batch priced off it, so no
    /// offer ever prices off a different number than its rivals.
    pub fn create_lot(
        env: Env,
        seller: Address,
        batches: Vec<BatchInput>,
        duration_secs: u64,
    ) -> Result<u64, Error> {
        let payout = MuxedAddress::from(&seller);
        Self::create_lot_inner(env, seller, payout, batches, duration_secs)
    }

    /// Same lot, with a seller-named payout destination (CAP-0084): a
    /// muxed contract W address (one seller smart account, a 64-bit id
    /// per lot or customer), a muxed M account, or any plain address.
    /// Settlement transfers to that exact destination, so the token's
    /// transfer event carries the id; KaratBid itself is refused, since
    /// it holds no custody and has no way to pay funds back out.
    pub fn create_lot_with_payout(
        env: Env,
        seller: Address,
        payout: MuxedAddress,
        batches: Vec<BatchInput>,
        duration_secs: u64,
    ) -> Result<u64, Error> {
        Self::create_lot_inner(env, seller, payout, batches, duration_secs)
    }

    fn create_lot_inner(
        env: Env,
        seller: Address,
        payout: MuxedAddress,
        batches: Vec<BatchInput>,
        duration_secs: u64,
    ) -> Result<u64, Error> {
        seller.require_auth();
        if payout.address() == env.current_contract_address() {
            return Err(Error::PayoutIsContract);
        }
        let cfg = Self::cfg(&env)?;
        if batches.is_empty() || batches.len() > MAX_BATCHES {
            return Err(Error::BadBatchCount);
        }
        if !(MIN_LOT_SECS..=MAX_LOT_SECS).contains(&duration_secs) {
            return Err(Error::BadLotDuration);
        }
        Self::settlement_scale(&env, &cfg)?;
        let price = Self::fresh_price(&env, &cfg)?;
        let now = env.ledger().timestamp();
        let mut out = Vec::new(&env);
        for b in batches.iter() {
            out.push_back(Batch {
                karat: b.karat,
                gross_mg: b.gross_mg,
                reference: reference_value(price.price, b.karat, b.gross_mg)?,
                status: BatchStatus::Open,
                accepted_offer: 0,
            });
        }
        let id: u64 = env.storage().instance().get(&Key::NextLot).unwrap_or(1);
        env.storage().instance().set(&Key::NextLot, &(id + 1));
        let lot = Lot {
            seller,
            payout: payout.address(),
            payout_id: payout.id(),
            payout_strkey: payout.to_strkey(),
            snapshot_price_raw: price.price,
            snapshot_timestamp: price.timestamp,
            created_at: now,
            expires_at: now + duration_secs,
            cancelled: false,
            batches: out,
        };
        Self::put_lot(&env, id, &lot);
        Ok(id)
    }

    /// A refiner's offer on one batch: payout share of the named reference,
    /// minus itemised deductions. The contract, not the bidder, computes net.
    #[allow(clippy::too_many_arguments)]
    pub fn place_offer(
        env: Env,
        buyer: Address,
        lot_id: u64,
        batch_index: u32,
        payout_bps: u32,
        refining: i128,
        handling: i128,
        assay: i128,
        expires_at: u64,
    ) -> Result<u64, Error> {
        buyer.require_auth();
        Self::cfg(&env)?;
        let now = env.ledger().timestamp();
        let lot = Self::lot(&env, lot_id)?;
        if lot.cancelled {
            return Err(Error::LotClosed);
        }
        if now >= lot.expires_at {
            return Err(Error::LotExpired);
        }
        // A buyer who is also the payout could never show the exact
        // balance gain settlement requires, so refuse that lot shape too.
        if buyer == lot.seller || buyer == lot.payout {
            return Err(Error::BuyerIsSeller);
        }
        let batch = lot.batches.get(batch_index).ok_or(Error::BadBatchIndex)?;
        if batch.status != BatchStatus::Open {
            return Err(Error::BatchNotOpen);
        }
        if payout_bps == 0 || payout_bps > MAX_PAYOUT_BPS {
            return Err(Error::BadPayoutBps);
        }
        if refining < 0 || handling < 0 || assay < 0 {
            return Err(Error::NegativeDeduction);
        }
        if expires_at <= now || expires_at > lot.expires_at {
            return Err(Error::BadOfferExpiry);
        }
        let gross = batch
            .reference
            .checked_mul(payout_bps as i128)
            .ok_or(Error::Arithmetic)?
            / 10_000;
        let deductions = refining
            .checked_add(handling)
            .and_then(|v| v.checked_add(assay))
            .ok_or(Error::Arithmetic)?;
        let net = gross.checked_sub(deductions).ok_or(Error::Arithmetic)?;
        if net <= 0 {
            return Err(Error::DeductionsPastValue);
        }
        let mut ids: Vec<u64> =
            env.storage().persistent().get(&Key::BatchOffers(lot_id, batch_index)).unwrap_or(Vec::new(&env));
        if ids.len() >= MAX_OFFERS_PER_BATCH {
            // Dead entries must not lock the batch for the rest of the lot
            // (plant-proved 2026-12-15: 64 offers expiring in 10 seconds
            // refused a fresh offer with TooManyOffers). Prune only when
            // full, keeping live unexpired ids, so ranking stays bounded;
            // pruned offer records remain readable by id.
            let mut live = Vec::new(&env);
            for old in ids.iter() {
                if let Some(o) = env.storage().persistent().get::<_, Offer>(&Key::Offer(old)) {
                    if o.status == OfferStatus::Live && now < o.expires_at {
                        live.push_back(old);
                    }
                }
            }
            ids = live;
            if ids.len() >= MAX_OFFERS_PER_BATCH {
                return Err(Error::TooManyOffers);
            }
        }
        let id: u64 = env.storage().instance().get(&Key::NextOffer).unwrap_or(1);
        env.storage().instance().set(&Key::NextOffer, &(id + 1));
        let offer = Offer {
            lot_id,
            batch_index,
            buyer,
            payout_bps,
            refining,
            handling,
            assay,
            net,
            expires_at,
            status: OfferStatus::Live,
        };
        Self::put_offer(&env, id, &offer);
        ids.push_back(id);
        env.storage().persistent().set(&Key::BatchOffers(lot_id, batch_index), &ids);
        env.storage().persistent().extend_ttl(&Key::BatchOffers(lot_id, batch_index), TTL_THRESHOLD, TTL_EXTEND_TO);
        Ok(id)
    }

    pub fn withdraw_offer(env: Env, buyer: Address, offer_id: u64) -> Result<(), Error> {
        buyer.require_auth();
        let mut offer = Self::offer(&env, offer_id)?;
        if offer.buyer != buyer {
            return Err(Error::WrongParty);
        }
        if offer.status != OfferStatus::Live {
            return Err(Error::OfferNotLive);
        }
        offer.status = OfferStatus::Withdrawn;
        Self::put_offer(&env, offer_id, &offer);
        Ok(())
    }

    /// The live, unexpired offer with the highest actual net on one batch.
    /// Ties go to the earlier offer. 0 means none. Headline percentage is
    /// deliberately not the ranking key.
    pub fn best_offer(env: Env, lot_id: u64, batch_index: u32) -> Result<u64, Error> {
        let lot = Self::lot(&env, lot_id)?;
        let batch = lot.batches.get(batch_index).ok_or(Error::BadBatchIndex)?;
        let now = env.ledger().timestamp();
        // A cancelled/expired lot or committed batch has no live winner,
        // whatever live-looking offers remain in storage.
        if lot.cancelled || now >= lot.expires_at || batch.status != BatchStatus::Open {
            return Ok(0);
        }
        let ids: Vec<u64> =
            env.storage().persistent().get(&Key::BatchOffers(lot_id, batch_index)).unwrap_or(Vec::new(&env));
        let (mut best, mut best_net) = (0u64, 0i128);
        for id in ids.iter() {
            if let Some(o) = env.storage().persistent().get::<_, Offer>(&Key::Offer(id)) {
                if o.batch_index == batch_index
                    && o.status == OfferStatus::Live
                    && now < o.expires_at
                    && o.net > best_net
                {
                    best = id;
                    best_net = o.net;
                }
            }
        }
        Ok(best)
    }

    pub fn accept_offer(env: Env, seller: Address, offer_id: u64) -> Result<(), Error> {
        seller.require_auth();
        let now = env.ledger().timestamp();
        let mut offer = Self::offer(&env, offer_id)?;
        let mut lot = Self::lot(&env, offer.lot_id)?;
        if lot.seller != seller {
            return Err(Error::WrongParty);
        }
        if lot.cancelled {
            return Err(Error::LotClosed);
        }
        if offer.status != OfferStatus::Live {
            return Err(Error::OfferNotLive);
        }
        if now >= offer.expires_at {
            return Err(Error::OfferExpired);
        }
        let mut batch = lot.batches.get(offer.batch_index).ok_or(Error::BadBatchIndex)?;
        if batch.status != BatchStatus::Open {
            return Err(Error::BatchNotOpen);
        }
        batch.status = BatchStatus::Accepted;
        batch.accepted_offer = offer_id;
        lot.batches.set(offer.batch_index, batch);
        offer.status = OfferStatus::Accepted;
        Self::put_lot(&env, offer.lot_id, &lot);
        Self::put_offer(&env, offer_id, &offer);
        Ok(())
    }

    /// Anyone may free a batch whose accepted offer lapsed unsettled, so a
    /// buyer who never shows up cannot lock a seller's gold forever.
    pub fn release_lapsed(env: Env, offer_id: u64) -> Result<(), Error> {
        let now = env.ledger().timestamp();
        let mut offer = Self::offer(&env, offer_id)?;
        if offer.status != OfferStatus::Accepted {
            return Err(Error::OfferNotAccepted);
        }
        if now < offer.expires_at {
            return Err(Error::OfferNotExpired);
        }
        let mut lot = Self::lot(&env, offer.lot_id)?;
        let mut batch = lot.batches.get(offer.batch_index).ok_or(Error::BadBatchIndex)?;
        if batch.accepted_offer == offer_id && batch.status == BatchStatus::Accepted {
            batch.status = BatchStatus::Open;
            batch.accepted_offer = 0;
            lot.batches.set(offer.batch_index, batch);
            Self::put_lot(&env, offer.lot_id, &lot);
        }
        offer.status = OfferStatus::Lapsed;
        Self::put_offer(&env, offer_id, &offer);
        Ok(())
    }

    /// Handoff: both parties authorise, the settlement asset moves directly
    /// buyer -> the seller's payout destination, and the batch is sold in the same transaction.
    pub fn settle(env: Env, offer_id: u64) -> Result<i128, Error> {
        let mut ids = Vec::new(&env);
        ids.push_back(offer_id);
        Self::settle_many(env, ids)
    }

    /// Several accepted batches in one transaction. Every offer is checked
    /// before any transfer, and a failed transfer fails the whole
    /// transaction, so no batch can end up sold-but-unpaid or paid-but-open.
    pub fn settle_many(env: Env, offer_ids: Vec<u64>) -> Result<i128, Error> {
        let cfg = Self::cfg(&env)?;
        Self::settlement_scale(&env, &cfg)?;
        if offer_ids.is_empty() || offer_ids.len() > MAX_BATCHES {
            return Err(Error::BadSettleCount);
        }
        for i in 0..offer_ids.len() {
            for j in (i + 1)..offer_ids.len() {
                if offer_ids.get(i) == offer_ids.get(j) {
                    return Err(Error::DuplicateOfferInBatch);
                }
            }
        }
        let now = env.ledger().timestamp();
        // Check everything first.
        for id in offer_ids.iter() {
            let offer = Self::offer(&env, id)?;
            let lot = Self::lot(&env, offer.lot_id)?;
            if offer.status != OfferStatus::Accepted {
                return Err(Error::OfferNotAccepted);
            }
            if now >= offer.expires_at {
                return Err(Error::OfferExpired);
            }
            let batch = lot.batches.get(offer.batch_index).ok_or(Error::BadBatchIndex)?;
            if batch.status != BatchStatus::Accepted || batch.accepted_offer != id {
                return Err(Error::BatchNotOpen);
            }
            offer.buyer.require_auth();
            lot.seller.require_auth();
        }
        let pay = token::Client::new(&env, &cfg.settlement_token);
        let mut total: i128 = 0;
        for id in offer_ids.iter() {
            let mut offer = Self::offer(&env, id)?;
            let mut lot = Self::lot(&env, offer.lot_id)?;
            // A transfer that returns Ok but delivers short (fee/short
            // token) must not mark the batch sold (plant-proved 2026-12-16).
            // Exact destination, muxed id included (CAP-0084); the gain
            // is checked on the underlying address, which is where a
            // muxed transfer actually lands.
            let destination = MuxedAddress::from_string(&lot.payout_strkey);
            let before = pay.balance(&lot.payout);
            pay.transfer(&offer.buyer, &destination, &offer.net);
            if pay.balance(&lot.payout).checked_sub(before) != Some(offer.net) {
                return Err(Error::SettlementShort);
            }
            let mut batch = lot.batches.get(offer.batch_index).ok_or(Error::BadBatchIndex)?;
            batch.status = BatchStatus::Sold;
            lot.batches.set(offer.batch_index, batch);
            offer.status = OfferStatus::Settled;
            Self::put_lot(&env, offer.lot_id, &lot);
            Self::put_offer(&env, id, &offer);
            total = total.checked_add(offer.net).ok_or(Error::Arithmetic)?;
        }
        Ok(total)
    }

    pub fn cancel_lot(env: Env, seller: Address, lot_id: u64) -> Result<(), Error> {
        seller.require_auth();
        let mut lot = Self::lot(&env, lot_id)?;
        if lot.seller != seller {
            return Err(Error::WrongParty);
        }
        // Only a pending accepted batch blocks cancellation: a sold batch
        // is finished and paid, so it must not stop the seller withdrawing
        // the still-open remainder (plant-proved 2026-12-16, error 30).
        if lot.batches.iter().any(|b| b.status == BatchStatus::Accepted) {
            return Err(Error::LotHasCommittedBatch);
        }
        lot.cancelled = true;
        Self::put_lot(&env, lot_id, &lot);
        Ok(())
    }

    pub fn get_lot(env: Env, lot_id: u64) -> Result<Lot, Error> {
        Self::lot(&env, lot_id)
    }

    pub fn get_offer(env: Env, offer_id: u64) -> Result<Offer, Error> {
        Self::offer(&env, offer_id)
    }

    pub fn batch_offers(env: Env, lot_id: u64, batch_index: u32) -> Result<Vec<u64>, Error> {
        // Absent is not empty (plant-proved 2026-12-16: a nonexistent lot
        // and a bad batch index both returned an empty list, exactly like
        // a real batch with no offers). Name the fault instead.
        let lot = Self::lot(&env, lot_id)?;
        lot.batches.get(batch_index).ok_or(Error::BadBatchIndex)?;
        Ok(env.storage().persistent().get(&Key::BatchOffers(lot_id, batch_index)).unwrap_or(Vec::new(&env)))
    }

    // ---------- delayed upgrade (single admin + ML-DSA, named as such) ----------

    /// Next upgrade nonce. Every accepted proposal consumes one, so a
    /// signature can never be replayed, even after a cancel.
    pub fn upgrade_nonce(env: Env) -> u64 {
        env.storage().instance().get(&Key::UpgradeNonce).unwrap_or(0)
    }

    /// The exact bytes the ML-DSA key must sign for `wasm_hash` at the
    /// current nonce: `karatbid:upgrade:v1:` + this contract's strkey +
    /// `:` + the 32 raw hash bytes + the nonce as 8 big-endian bytes,
    /// signed with FIPS 204 context `karatbid-upgrade-v1`. Public so a
    /// signer can check its own construction against the contract.
    pub fn upgrade_message(env: Env, wasm_hash: BytesN<32>) -> Result<Bytes, Error> {
        Self::cfg(&env)?;
        Ok(Self::upgrade_bytes(&env, &wasm_hash))
    }

    fn upgrade_bytes(env: &Env, wasm_hash: &BytesN<32>) -> Bytes {
        let mut m = Bytes::from_slice(env, b"karatbid:upgrade:v1:");
        m.append(&env.current_contract_address().to_string().to_bytes());
        m.extend_from_slice(b":");
        m.append(&wasm_hash.to_bytes());
        m.extend_from_slice(&Self::upgrade_nonce(env.clone()).to_be_bytes());
        m
    }

    /// Propose a replacement. Two independent gates: the named admin
    /// authorises, AND a ML-DSA-44 signature (CAP-0087 host function)
    /// over `upgrade_message` verifies against the key fixed at init.
    /// A bad, wrong-hash, wrong-contract or replayed signature traps in
    /// the host function and the whole transaction fails; there is no
    /// error-code path around it. ML-DSA-44 is FIPS 204 category 2, the
    /// smallest set; network transaction signatures stay Ed25519, so
    /// this hardens upgrade control only, not accounts or funds.
    pub fn propose_upgrade(
        env: Env,
        wasm_hash: BytesN<32>,
        signature: BytesN<2420>,
    ) -> Result<u64, Error> {
        let cfg = Self::cfg(&env)?;
        cfg.admin.require_auth();
        let nonce = Self::upgrade_nonce(env.clone());
        env.crypto().ml_dsa_44_verify(
            &cfg.upgrade_pq_key,
            &Self::upgrade_bytes(&env, &wasm_hash),
            &signature,
            &Bytes::from_slice(&env, UPGRADE_PQ_CONTEXT),
        );
        env.storage()
            .instance()
            .set(&Key::UpgradeNonce, &nonce.checked_add(1).ok_or(Error::Arithmetic)?);
        let eta = env.ledger().timestamp() + UPGRADE_DELAY_SECS;
        env.storage().instance().set(&Key::Upgrade, &UpgradeProposal { wasm_hash, eta });
        Ok(eta)
    }

    pub fn cancel_upgrade(env: Env) -> Result<(), Error> {
        let cfg = Self::cfg(&env)?;
        cfg.admin.require_auth();
        if !env.storage().instance().has(&Key::Upgrade) {
            return Err(Error::NoUpgradeProposed);
        }
        env.storage().instance().remove(&Key::Upgrade);
        Ok(())
    }

    pub fn execute_upgrade(env: Env) -> Result<(), Error> {
        let cfg = Self::cfg(&env)?;
        cfg.admin.require_auth();
        let p: UpgradeProposal =
            env.storage().instance().get(&Key::Upgrade).ok_or(Error::NoUpgradeProposed)?;
        if env.ledger().timestamp() < p.eta {
            return Err(Error::UpgradeTooEarly);
        }
        env.storage().instance().remove(&Key::Upgrade);
        env.deployer().update_current_contract(ContractExecutable::Wasm(p.wasm_hash));
        Ok(())
    }

    pub fn pending_upgrade(env: Env) -> Option<UpgradeProposal> {
        env.storage().instance().get(&Key::Upgrade)
    }

    // ---------- internals ----------

    fn cfg(env: &Env) -> Result<Config, Error> {
        let cfg = env.storage().instance().get(&Key::Config).ok_or(Error::NotInitialised)?;
        // Instance state (config, counters, upgrade) must not archive
        // before the persistent lots it governs (plant-proved 2026-12-16:
        // instance TTL 4095 ledgers against persistent 200,000; both now TTL_EXTEND_TO).
        env.storage().instance().extend_ttl(TTL_THRESHOLD, TTL_EXTEND_TO);
        Ok(cfg)
    }

    fn settlement_scale(env: &Env, cfg: &Config) -> Result<(), Error> {
        // Re-check at consumption, like the oracle scales: a settlement
        // asset that changes decimals after init would silently rescale
        // every stored net (plant-proved 2026-12-16, 7 -> 6).
        if token::Client::new(env, &cfg.settlement_token).decimals() != SETTLEMENT_DECIMALS {
            return Err(Error::SettlementDecimalsWrong);
        }
        Ok(())
    }

    fn fresh_price(env: &Env, cfg: &Config) -> Result<Sep40PriceData, Error> {
        let o = OracleClient::new(env, &cfg.oracle);
        // Re-check the scales at consumption, not only at init: an oracle
        // that changes its base or decimals must fail closed here.
        if o.base() != Sep40Asset::Other(symbol_short!("USD")) {
            return Err(Error::OracleBaseNotUsd);
        }
        if o.decimals() != ORACLE_DECIMALS {
            return Err(Error::OracleDecimalsWrong);
        }
        let p = o
            .lastprice(&Sep40Asset::Stellar(cfg.reference_token.clone()))
            .ok_or(Error::FeedMissing)?;
        if p.price <= 0 || p.price > MAX_PRICE_RAW {
            return Err(Error::PriceOutOfRange);
        }
        let now = env.ledger().timestamp();
        if p.timestamp > now + MAX_FUTURE_SKEW_SECS {
            return Err(Error::FeedFromFuture);
        }
        if now.saturating_sub(p.timestamp) > cfg.max_age_secs {
            return Err(Error::FeedStale);
        }
        Ok(p)
    }

    fn lot(env: &Env, id: u64) -> Result<Lot, Error> {
        env.storage().persistent().get(&Key::Lot(id)).ok_or(Error::LotNotFound)
    }

    fn offer(env: &Env, id: u64) -> Result<Offer, Error> {
        env.storage().persistent().get(&Key::Offer(id)).ok_or(Error::OfferNotFound)
    }

    fn put_lot(env: &Env, id: u64, lot: &Lot) {
        env.storage().persistent().set(&Key::Lot(id), lot);
        env.storage().persistent().extend_ttl(&Key::Lot(id), TTL_THRESHOLD, TTL_EXTEND_TO);
    }

    fn put_offer(env: &Env, id: u64, offer: &Offer) {
        env.storage().persistent().set(&Key::Offer(id), offer);
        env.storage().persistent().extend_ttl(&Key::Offer(id), TTL_THRESHOLD, TTL_EXTEND_TO);
    }
}

#[cfg(test)]
mod test;
