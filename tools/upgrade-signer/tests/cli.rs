//! Signer CLI tests: exact message bytes, malformed input refused by
//! name, and key files never overwritten. Synthetic seeds only, in a
//! temporary directory each test removes.

use std::path::PathBuf;
use std::process::{Command, Output};

// Checksum-valid C strkey, the same fixture the contract tests read.
const CONTRACT: &str = "CAAACAQDAQCQMBYIBEFAWDANBYHRAEISCMKBKFQXDAMRUGY4DUPB6N4O";
const HASH: &str = "0909090909090909090909090909090909090909090909090909090909090909";

fn run(args: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_karatbid-upgrade-signer"))
        .args(args)
        .output()
        .expect("signer binary")
}
fn ok(args: &[&str]) -> String {
    let o = run(args);
    assert!(o.status.success(), "{args:?}: {}", String::from_utf8_lossy(&o.stderr));
    String::from_utf8(o.stdout).unwrap().trim().to_string()
}
fn refused(args: &[&str], why: &str) {
    let o = run(args);
    assert_eq!(o.status.code(), Some(2), "{args:?} was not refused");
    assert!(o.stdout.is_empty(), "{args:?} printed on refusal");
    let err = String::from_utf8_lossy(&o.stderr);
    assert!(err.contains(why), "{args:?}: wanted {why:?}, got {err:?}");
}

struct Dir(PathBuf);
impl Dir {
    fn new(name: &str) -> Self {
        let p = std::env::temp_dir().join(format!("kb-signer-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&p);
        std::fs::create_dir_all(&p).unwrap();
        Dir(p)
    }
    fn path(&self, name: &str) -> String {
        self.0.join(name).to_string_lossy().into_owned()
    }
}
impl Drop for Dir {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

#[test]
fn message_is_the_exact_contract_bytes() {
    let got = ok(&["message", "--contract", CONTRACT, "--wasm-hash", HASH, "--nonce", "258"]);
    // Built here from the stated shape, not by calling the library:
    // prefix, strkey, colon, 32 raw hash bytes, nonce big-endian.
    let mut want = b"karatbid:upgrade:v1:".to_vec();
    want.extend_from_slice(CONTRACT.as_bytes());
    want.push(b':');
    want.extend_from_slice(&[9u8; 32]);
    want.extend_from_slice(&258u64.to_be_bytes());
    assert_eq!(got, karatbid_upgrade_signer::hex(&want));
    assert_eq!(got.len(), want.len() * 2);
    // Nonce and hash are in the bytes, so changing either changes them.
    let other = ok(&["message", "--contract", CONTRACT, "--wasm-hash", HASH, "--nonce", "259"]);
    assert_ne!(got, other);
    // A 0x prefix is the same hash, and the widest nonce round-trips.
    let prefixed = ok(&[
        "message", "--contract", CONTRACT, "--wasm-hash", &format!("0x{HASH}"),
        "--nonce", "18446744073709551615",
    ]);
    assert!(prefixed.ends_with("ffffffffffffffff"));
}

#[test]
fn signing_is_deterministic_and_bound_to_its_target() {
    let d = Dir::new("sign");
    let key = d.path("seed");
    std::fs::write(&key, [7u8; 32]).unwrap();
    let public = ok(&["public-key", "--key-file", &key]);
    assert_eq!(public.len(), 1312 * 2);
    assert_eq!(public, karatbid_upgrade_signer::hex(&karatbid_upgrade_signer::verifying_key(&[7u8; 32])));
    let sign = |nonce: &str, hash: &str| {
        ok(&["sign", "--key-file", &key, "--contract", CONTRACT, "--wasm-hash", hash, "--nonce", nonce])
    };
    let sig = sign("0", HASH);
    assert_eq!(sig.len(), 2420 * 2);
    assert_eq!(sig, sign("0", HASH), "deterministic signing drifted");
    assert_ne!(sig, sign("1", HASH), "nonce not bound");
    assert_ne!(sig, sign("0", &"08".repeat(32)), "hash not bound");
    // The CLI and the library the contract tests use agree byte for byte.
    assert_eq!(
        sig,
        karatbid_upgrade_signer::hex(&karatbid_upgrade_signer::sign(&[7u8; 32], CONTRACT, &[9u8; 32], 0))
    );
}

#[test]
fn malformed_input_is_refused_by_name() {
    let bad_checksum = format!("{}A", &CONTRACT[..55]);
    for contract in [bad_checksum.as_str(), "CAAA", CONTRACT.to_lowercase().as_str(),
                     "GAAACAQDAQCQMBYIBEFAWDANBYHRAEISCMKBKFQXDAMRUGY4DUPB6N4O"] {
        refused(&["message", "--contract", contract, "--wasm-hash", HASH, "--nonce", "0"],
                "checksum-valid");
    }
    refused(&["message", "--contract", CONTRACT, "--wasm-hash", "0909", "--nonce", "0"],
            "32 bytes");
    refused(&["message", "--contract", CONTRACT, "--wasm-hash", &"0".repeat(63), "--nonce", "0"],
            "odd length");
    refused(&["message", "--contract", CONTRACT, "--wasm-hash", &"zz".repeat(32), "--nonce", "0"],
            "bad hex");
    for nonce in ["-1", "18446744073709551616", "1.0", "one", ""] {
        refused(&["message", "--contract", CONTRACT, "--wasm-hash", HASH, "--nonce", nonce],
                "u64");
    }
    refused(&["message", "--contract", CONTRACT, "--wasm-hash", HASH], "missing --nonce");
    refused(&["message", "--contract", CONTRACT, "--contract", CONTRACT], "duplicate");
    refused(&["message", "--contract", CONTRACT, "--wat", "1"], "unexpected");
    refused(&["message", "--contract"], "valueless");
    refused(&["frobnicate"], "commands:");
    refused(&[], "commands:");
}

#[test]
fn key_file_refusals_and_keygen_permissions() {
    let d = Dir::new("keys");
    let key = d.path("seed");
    let public = ok(&["keygen", "--key-file", &key]);
    assert_eq!(public.len(), 1312 * 2);
    let seed = std::fs::read(&key).unwrap();
    assert_eq!(seed.len(), 32);
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        assert_eq!(std::fs::metadata(&key).unwrap().permissions().mode() & 0o777, 0o600);
    }
    assert_eq!(ok(&["public-key", "--key-file", &key]), public);
    // Existing key: refused, and the bytes are exactly what they were.
    refused(&["keygen", "--key-file", &key], "already exists");
    assert_eq!(std::fs::read(&key).unwrap(), seed);
    for (name, bytes) in [("short", 31usize), ("long", 33), ("empty", 0)] {
        let p = d.path(name);
        std::fs::write(&p, std::vec![7u8; bytes]).unwrap();
        refused(&["public-key", "--key-file", &p], "exactly 32 raw bytes");
        refused(&["sign", "--key-file", &p, "--contract", CONTRACT,
                  "--wasm-hash", HASH, "--nonce", "0"], "exactly 32 raw bytes");
    }
    refused(&["public-key", "--key-file", &d.path("absent")], "read key file");
}

#[test]
fn hex_helpers_round_trip_and_refuse() {
    use karatbid_upgrade_signer::{hex, unhex};
    assert_eq!(hex(&[0, 15, 255]), "000fff");
    assert_eq!(unhex("000fff").unwrap(), std::vec![0, 15, 255]);
    assert_eq!(unhex("0x000FFF").unwrap(), std::vec![0, 15, 255]);
    assert!(unhex("0").is_err());
    assert!(unhex("zz").is_err());
    assert!(unhex("éé").is_err());
}
