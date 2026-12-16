//! Controlled mock SEP-40 oracle — TEST ONLY, never a live feed.
//!
//! RedStone's XAUM SEP-40 feed is proven on Stellar mainnet only in this
//! project's records (2026-12-14 read); no testnet XAUM feed has been proven
//! by us. The honest testnet journey therefore needs a clearly labelled
//! controlled mock, seeded by its admin from a dated live mainnet read that
//! is recorded beside the journey — never presented as a live feed, and
//! never deployed anywhere a reader could mistake it for one.
//!
//! It implements only the SEP-40 read surface KaratBid consumes
//! (`base`, `decimals`, `lastprice`), plus `is_mock()` so any judge reading
//! the contract can see what it is. There is no default price: until the
//! admin seeds one, `lastprice` returns `None`, and it answers only for the
//! one reference token named at init.

#![no_std]

use soroban_sdk::{
    contract, contracterror, contractimpl, contracttype, symbol_short, Address, Env, Symbol,
};

/// Same scale as the mainnet feed KaratBid accepts; fixed, not configurable,
/// so a mock cannot silently teach the contract a different convention.
pub const MOCK_DECIMALS: u32 = 8;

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

#[contracterror]
#[derive(Clone, Copy, Debug, PartialEq)]
#[repr(u32)]
pub enum Error {
    AlreadyInitialised = 1,
    NotInitialised = 2,
    NonPositivePrice = 3,
}

#[contracttype]
enum Key {
    Admin,
    ReferenceToken,
    Price,
}

#[contract]
pub struct ControlledMockOracle;

#[contractimpl]
impl ControlledMockOracle {
    pub fn init(env: Env, admin: Address, reference_token: Address) -> Result<(), Error> {
        admin.require_auth();
        if env.storage().instance().has(&Key::Admin) {
            return Err(Error::AlreadyInitialised);
        }
        env.storage().instance().set(&Key::Admin, &admin);
        env.storage().instance().set(&Key::ReferenceToken, &reference_token);
        env.storage().instance().extend_ttl(100_000, 200_000);
        Ok(())
    }

    /// Admin seeds one dated read. The timestamp is the read's own time as
    /// recorded by the operator; the mock does not invent freshness, so
    /// KaratBid's staleness rules still apply to whatever is seeded.
    pub fn set_price(env: Env, price: i128, timestamp: u64) -> Result<(), Error> {
        let admin: Address =
            env.storage().instance().get(&Key::Admin).ok_or(Error::NotInitialised)?;
        admin.require_auth();
        if price <= 0 {
            return Err(Error::NonPositivePrice);
        }
        env.storage()
            .instance()
            .set(&Key::Price, &Sep40PriceData { price, timestamp });
        env.storage().instance().extend_ttl(100_000, 200_000);
        Ok(())
    }

    pub fn clear_price(env: Env) -> Result<(), Error> {
        let admin: Address =
            env.storage().instance().get(&Key::Admin).ok_or(Error::NotInitialised)?;
        admin.require_auth();
        env.storage().instance().remove(&Key::Price);
        Ok(())
    }

    /// Always true. This contract is a controlled test double.
    pub fn is_mock() -> bool {
        true
    }

    pub fn base() -> Sep40Asset {
        Sep40Asset::Other(symbol_short!("USD"))
    }

    pub fn decimals() -> u32 {
        MOCK_DECIMALS
    }

    pub fn lastprice(env: Env, asset: Sep40Asset) -> Option<Sep40PriceData> {
        let token: Address = env.storage().instance().get(&Key::ReferenceToken)?;
        if asset != Sep40Asset::Stellar(token) {
            return None;
        }
        env.storage().instance().get(&Key::Price)
    }
}

#[cfg(test)]
mod test {
    use super::*;
    use soroban_sdk::testutils::Address as _;

    #[test]
    fn mock_is_labelled_unset_by_default_and_asset_bound() {
        let env = Env::default();
        env.mock_all_auths();
        let admin = Address::generate(&env);
        let token = Address::generate(&env);
        let id = env.register(ControlledMockOracle, ());
        let c = ControlledMockOracleClient::new(&env, &id);
        assert!(c.is_mock());
        assert_eq!(c.decimals(), 8);
        assert_eq!(c.base(), Sep40Asset::Other(symbol_short!("USD")));
        // Before init and before seeding there is no price to mistake for live.
        assert_eq!(c.lastprice(&Sep40Asset::Stellar(token.clone())), None);
        c.init(&admin, &token);
        assert_eq!(c.lastprice(&Sep40Asset::Stellar(token.clone())), None);
        assert_eq!(c.try_init(&admin, &token), Err(Ok(Error::AlreadyInitialised)));
        assert_eq!(c.try_set_price(&0, &1_000), Err(Ok(Error::NonPositivePrice)));
        assert_eq!(c.try_set_price(&-1, &1_000), Err(Ok(Error::NonPositivePrice)));
        // Recorded 2026-12-14 mainnet read, as a fixture only.
        c.set_price(&367_760_500_000, &1_000);
        assert_eq!(
            c.lastprice(&Sep40Asset::Stellar(token.clone())),
            Some(Sep40PriceData { price: 367_760_500_000, timestamp: 1_000 })
        );
        // A different asset gets nothing, not the seeded token's price.
        assert_eq!(c.lastprice(&Sep40Asset::Stellar(Address::generate(&env))), None);
        assert_eq!(c.lastprice(&Sep40Asset::Other(symbol_short!("XAUM"))), None);
        c.clear_price();
        assert_eq!(c.lastprice(&Sep40Asset::Stellar(token)), None);
    }
}
