//! ML-DSA-44 (FIPS 204, CAP-0087) upgrade signing for KaratBid.
//!
//! The contract verifies with the Protocol 30 host function; this crate is
//! the off-chain half, using RustCrypto's maintained `ml-dsa` crate (the
//! same crate soroban-sdk 30 uses in its own ML-DSA tests). It never holds
//! a key of its own: the binary reads a 32-byte seed file whose path the
//! caller names, and no seed belongs in this repository.

use ml_dsa::{MlDsa44, Seed, SigningKey};

pub const CONTEXT: &[u8] = b"karatbid-upgrade-v1";

/// Exact message the contract builds in `upgrade_message`:
/// `karatbid:upgrade:v1:` + contract strkey + `:` + 32 hash bytes +
/// nonce as 8 big-endian bytes.
pub fn message(contract_strkey: &str, wasm_hash: &[u8; 32], nonce: u64) -> Vec<u8> {
    let mut m = b"karatbid:upgrade:v1:".to_vec();
    m.extend_from_slice(contract_strkey.as_bytes());
    m.push(b':');
    m.extend_from_slice(wasm_hash);
    m.extend_from_slice(&nonce.to_be_bytes());
    m
}

pub fn verifying_key(seed: &[u8; 32]) -> [u8; 1312] {
    let sk = SigningKey::<MlDsa44>::from_seed(&Seed::from(*seed));
    sk.expanded_key().verifying_key().encode().as_slice().try_into().unwrap()
}

pub fn sign(seed: &[u8; 32], contract_strkey: &str, wasm_hash: &[u8; 32], nonce: u64) -> [u8; 2420] {
    let sk = SigningKey::<MlDsa44>::from_seed(&Seed::from(*seed));
    let sig = sk
        .expanded_key()
        .sign_deterministic(&message(contract_strkey, wasm_hash, nonce), CONTEXT)
        .expect("ML-DSA-44 signing");
    sig.encode().as_slice().try_into().unwrap()
}

pub fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

pub fn unhex(s: &str) -> Result<Vec<u8>, String> {
    let s = s.strip_prefix("0x").unwrap_or(s);
    if !s.is_ascii() || s.len() % 2 != 0 {
        return Err("hex has odd length".into());
    }
    (0..s.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&s[i..i + 2], 16).map_err(|_| "bad hex".to_string()))
        .collect()
}
