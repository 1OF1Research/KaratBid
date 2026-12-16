//! Usage (seed file = 32 raw bytes, caller-named path, never in a repo):
//!   karatbid-upgrade-signer keygen     --key-file PATH
//!   karatbid-upgrade-signer public-key --key-file PATH
//!   karatbid-upgrade-signer message --contract C... --wasm-hash HEX --nonce N
//!   karatbid-upgrade-signer sign --key-file PATH --contract C... --wasm-hash HEX --nonce N
//! keygen/public-key print the 1312-byte verifying key as hex (the init
//! argument); sign prints the 2420-byte signature as hex; message prints
//! the exact signed bytes as hex, to compare with `upgrade_message`.

use karatbid_upgrade_signer::{hex, message, sign, unhex, verifying_key};
use std::{fs, io::Read, process::exit};

fn arg(args: &[String], name: &str) -> String {
    args.windows(2)
        .find(|w| w[0] == name)
        .map(|w| w[1].clone())
        .unwrap_or_else(|| die(&format!("missing {name}")))
}
fn die(m: &str) -> ! {
    eprintln!("{m}");
    exit(2)
}
fn seed(path: &str) -> [u8; 32] {
    let b = fs::read(path).unwrap_or_else(|e| die(&format!("read key file: {e}")));
    b.as_slice().try_into().unwrap_or_else(|_| die("key file must be exactly 32 raw bytes"))
}
fn valid_contract(s: &str) -> bool {
    // SEP-0023 C strkey: base32, version 2<<3, 32 bytes, CRC16-XModem LE.
    if s.len() != 56 || !s.is_ascii() { return false; }
    let (mut bits, mut n, mut raw) = (0u32, 0, Vec::new());
    for c in s.bytes() {
        let v = match c { b'A'..=b'Z' => c - b'A', b'2'..=b'7' => c - b'2' + 26, _ => return false };
        bits = (bits << 5) | v as u32; n += 5;
        if n >= 8 { n -= 8; raw.push((bits >> n) as u8); }
    }
    if raw.len() != 35 || raw[0] != 2 << 3 { return false; }
    let mut crc = 0u16;
    for &b in &raw[..33] {
        crc ^= (b as u16) << 8;
        for _ in 0..8 { crc = if crc & 0x8000 != 0 { (crc << 1) ^ 0x1021 } else { crc << 1 }; }
    }
    crc.to_le_bytes() == raw[33..]
}
fn target(args: &[String]) -> (String, [u8; 32], u64) {
    let c = arg(args, "--contract");
    if !valid_contract(&c) {
        die("--contract must be a checksum-valid C... strkey");
    }
    let h = unhex(&arg(args, "--wasm-hash")).unwrap_or_else(|e| die(&e));
    let h: [u8; 32] = h.as_slice().try_into().unwrap_or_else(|_| die("--wasm-hash must be 32 bytes"));
    let n: u64 = arg(args, "--nonce").parse().unwrap_or_else(|_| die("--nonce must be a u64"));
    (c, h, n)
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    {
        let allowed = ["--key-file", "--contract", "--wasm-hash", "--nonce"];
        let mut seen = Vec::new();
        let mut i = 1;
        while i < args.len() {
            if !allowed.contains(&args[i].as_str()) || seen.contains(&args[i]) || i + 1 >= args.len() {
                die("unexpected, duplicate or valueless argument");
            }
            seen.push(args[i].clone()); i += 2;
        }
    }
    match args.first().map(String::as_str) {
        Some("keygen") => {
            let path = arg(&args, "--key-file");
            if std::path::Path::new(&path).exists() {
                die("key file already exists; refusing to overwrite");
            }
            let mut b = [0u8; 32];
            fs::File::open("/dev/urandom")
                .and_then(|mut f| f.read_exact(&mut b))
                .unwrap_or_else(|e| die(&format!("urandom: {e}")));
            let mut o = fs::OpenOptions::new();
            o.write(true).create_new(true);
            #[cfg(unix)]
            {
                use std::os::unix::fs::OpenOptionsExt;
                o.mode(0o600);
            }
            use std::io::Write;
            o.open(&path)
                .and_then(|mut f| f.write_all(&b))
                .unwrap_or_else(|e| die(&format!("write key file: {e}")));
            println!("{}", hex(&verifying_key(&b)));
        }
        Some("public-key") => println!("{}", hex(&verifying_key(&seed(&arg(&args, "--key-file"))))),
        Some("message") => {
            let (c, h, n) = target(&args);
            println!("{}", hex(&message(&c, &h, n)));
        }
        Some("sign") => {
            let (c, h, n) = target(&args);
            println!("{}", hex(&sign(&seed(&arg(&args, "--key-file")), &c, &h, n)));
        }
        _ => die("commands: keygen | public-key | message | sign (see source header)"),
    }
}
