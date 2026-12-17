//! Seller-owned payout account, the contract behind a muxed W address.
//!
//! CAP-0084 (Protocol 30) lets one contract address carry a 64-bit id, so
//! a seller deploys this once and names `W...(this contract, lot id)` as
//! each lot's payout in KaratBid. Every settlement lands here, and the
//! token's transfer event carries the id, so which lot paid what is
//! auditable on-chain with no per-lot deployment and no off-chain book.
//!
//! Bounds, plainly: the id is attribution in the transfer event, not a
//! sub-balance this contract enforces — funds pool here and only the
//! owner can move them. KaratBid never holds them. No upgrade function:
//! the whole surface is init, owner, withdraw.

#![no_std]

use soroban_sdk::{
    contract, contracterror, contractimpl, contracttype, token, Address, Env, MuxedAddress,
};

#[contracterror]
#[derive(Clone, Copy, Debug, PartialEq)]
#[repr(u32)]
pub enum Error {
    AlreadyInitialised = 1,
    NotInitialised = 2,
    BadAmount = 3,
}

#[contracttype]
enum Key {
    Owner,
}

#[contract]
pub struct PayoutAccount;

#[contractimpl]
impl PayoutAccount {
    pub fn init(env: Env, owner: Address) -> Result<(), Error> {
        owner.require_auth();
        if env.storage().instance().has(&Key::Owner) {
            return Err(Error::AlreadyInitialised);
        }
        env.storage().instance().set(&Key::Owner, &owner);
        env.storage().instance().extend_ttl(300_000, 400_000);
        Ok(())
    }

    pub fn owner(env: Env) -> Result<Address, Error> {
        env.storage().instance().get(&Key::Owner).ok_or(Error::NotInitialised)
    }

    /// Owner-only: move `amount` of `token` from this account to `to`.
    pub fn withdraw(env: Env, token: Address, to: Address, amount: i128) -> Result<(), Error> {
        Self::owner(env.clone())?.require_auth();
        if amount <= 0 {
            return Err(Error::BadAmount);
        }
        env.storage().instance().extend_ttl(300_000, 400_000);
        let destination = MuxedAddress::from(&to);
        token::Client::new(&env, &token)
            .transfer(&env.current_contract_address(), &destination, &amount);
        Ok(())
    }
}

#[cfg(test)]
mod test {
    use super::*;
    use soroban_sdk::{testutils::Address as _, token};

    #[test]
    fn only_owner_withdraws_and_init_is_once() {
        let env = Env::default();
        env.mock_all_auths();
        let owner = Address::generate(&env);
        let id = env.register(PayoutAccount, ());
        let c = PayoutAccountClient::new(&env, &id);
        assert_eq!(c.try_owner(), Err(Ok(Error::NotInitialised)));
        c.init(&owner);
        assert_eq!(c.try_init(&owner), Err(Ok(Error::AlreadyInitialised)));
        let sac = env.register_stellar_asset_contract_v2(Address::generate(&env));
        token::StellarAssetClient::new(&env, &sac.address()).mint(&id, &1_000);
        assert_eq!(c.try_withdraw(&sac.address(), &owner, &0), Err(Ok(Error::BadAmount)));
        env.set_auths(&[]);
        assert!(c.try_withdraw(&sac.address(), &owner, &400).is_err(), "unauthorised withdraw");
        env.mock_all_auths();
        c.withdraw(&sac.address(), &owner, &400);
        assert_eq!(token::Client::new(&env, &sac.address()).balance(&owner), 400);
        assert_eq!(token::Client::new(&env, &sac.address()).balance(&id), 600);
    }

    #[test]
    fn owner_failures_leave_the_balance_where_it_is() {
        use soroban_sdk::{testutils::{MockAuth, MockAuthInvoke}, IntoVal};
        let env = Env::default();
        env.mock_all_auths();
        let owner = Address::generate(&env);
        let stranger = Address::generate(&env);
        let id = env.register(PayoutAccount, ());
        let c = PayoutAccountClient::new(&env, &id);
        let sac = env.register_stellar_asset_contract_v2(Address::generate(&env));
        // Before init there is no owner to authorise a withdrawal.
        assert_eq!(c.try_withdraw(&sac.address(), &owner, &1), Err(Ok(Error::NotInitialised)));
        c.init(&owner);
        token::StellarAssetClient::new(&env, &sac.address()).mint(&id, &1_000);
        assert_eq!(c.try_withdraw(&sac.address(), &owner, &-1), Err(Ok(Error::BadAmount)));
        // A stranger authorising the exact withdrawal is not the owner.
        let draw = MockAuthInvoke {
            contract: &id, fn_name: "withdraw",
            args: (&sac.address(), &stranger, 400i128).into_val(&env), sub_invokes: &[],
        };
        env.mock_auths(&[MockAuth { address: &stranger, invoke: &draw }]);
        assert!(c.try_withdraw(&sac.address(), &stranger, &400).is_err());
        env.mock_all_auths();
        // Past the balance fails whole, never a partial payout.
        assert!(c.try_withdraw(&sac.address(), &owner, &1_001).is_err());
        assert_eq!(token::Client::new(&env, &sac.address()).balance(&id), 1_000);
        assert_eq!(token::Client::new(&env, &sac.address()).balance(&stranger), 0);
        // The owner can still take the exact whole balance.
        c.withdraw(&sac.address(), &owner, &1_000);
        assert_eq!(token::Client::new(&env, &sac.address()).balance(&id), 0);
    }
}
