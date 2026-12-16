#!/usr/bin/env python3
"""Judge-runnable KaratBid testnet journey, shipped rather than narrated.

What it does, only with --execute: fresh controlled testnet accounts funded
by Friendbot, a labelled controlled mock oracle seeded with a dated price
the caller supplies (never invented here, never a live feed), a labelled
TESTDOLLAR asset contract (not USDT0, no value), the seller payout account
and KaratBid deployed and initialised in the same run (v1 init is a
separate call: this script initialises immediately and reads the config
back, and stops if anyone else got there first), the headline-flip lot
first, paid to a muxed W address with seller-chosen id 1, verified
against the lot actually created, dual-authorisation
settlement, owner withdraw, an ML-DSA upgrade proposal made and cancelled
(never executed), the W transfer event read back from RPC, and the
CAP-0088 millisecond audit over every transaction hash. Results land in
<private-dir>/journey.json; keys stay in that caller-chosen private
directory (mode 700, files 600), are never printed, and never enter a
command line: the Stellar CLI only ever builds transactions for public
keys (--build-only), and this script signs them.

The dual-authorisation cure is in `submit`: Stellar CLI 30.0.1 `tx sign`
adds an envelope signature and leaves a non-source Soroban auth entry void
(measured 2026-12-16, TxBadAuthExtra, kept in TESTNET.md). Here every
address auth entry is signed with stellar-sdk `authorize_entry` by the
account it names, and only the source signs the envelope.

Safety shape: testnet passphrase only unless the caller names another
test network explicitly; every contract invoke is simulated (--send=no)
before it is built; a submission whose outcome is unknown stops the run
for a human read-back, never a retry; an existing journey.json or keys
file refuses a second run in the same directory.

  python3 client/journey.py --self-test
  python3 client/journey.py --private-dir /path/outside/repo --dry-run
  python3 client/journey.py --private-dir /path/outside/repo --execute \
      --price-raw <8-decimal USD per XAUM token> --price-timestamp <unix> \
      --reference-token <C... asset id the mock answers for>

Demonstrated 2026-12-16 in one complete fresh controlled testnet run
(TESTNET.md); earlier failed attempts are recorded there too.

Prerequisites: stellar CLI 30.0.1, cargo, Python 3.10+ with
client/requirements.txt, and `stellar contract build` already run.
"""
import argparse, hashlib, json, os, re, secrets, subprocess, sys, time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTNET_PASSPHRASE = "Test SDF Network ; September 2015"
STEPS = [
    "friendbot accounts (admin, seller, refiner_a, refiner_b)",
    "ML-DSA-44 keygen (seed only in the private directory)",
    "upload mock, payout and KaratBid WASM; deploy TESTDOLLAR asset contract",
    "deploy and immediately initialise labelled mock, payout and KaratBid; read config back",
    "seed mock with the caller-supplied dated price; trustlines",
    "W lot first (seller-chosen id 1, verified), headline-flip offers, best_offer",
    "mint exact winning net, accept, dual-authorisation settle, withdraw",
    "ML-DSA upgrade proposal and cancel (never executed)",
    "W transfer event read-back, duplicate-settle simulation refused",
    "CAP-0088 millisecond audit over every hash; journey.json",
]


class Stop(Exception):
    pass


def reference_value(price_raw, karat, gross_mg):
    """The contract's named convention, mirrored to check its read-back."""
    return price_raw * gross_mg * karat * 10_000 // (24 * 311_034_768 * 10)


def net_of(reference, bps, deductions):
    return reference * bps // 10_000 - deductions


def parse_cli(out):
    """Stellar CLI prints the result as JSON on stdout (logs go to stderr)."""
    text = out.strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"[\"']?([CGWM][A-Z2-7]{55,})[\"']?", text)
        if m:
            return m.group(1)
        raise Stop(f"unreadable CLI output: {text[:200]}")


def friendbot_request(base, public_key):
    """Friendbot refuses a bare python-urllib user-agent (HTTP 403,
    measured 2026-12-16); a named user-agent funds fine."""
    return urllib.request.Request(f"{base}?addr={public_key}",
                                  headers={"User-Agent": "KaratBid-journey/1.0"})


def check_private_dir(path):
    p = Path(path).expanduser().resolve()
    if p == ROOT or ROOT in p.parents:
        raise Stop("private directory must be outside this repository")
    return p


def cli_args(cfg, source_public):
    return ["--rpc-url", cfg.rpc_url, "--network-passphrase", cfg.network_passphrase,
            "--source-account", source_public, "--config-dir", str(cfg.private / "stellar-config")]


def invoke_cmd(cfg, source_public, contract, fn, fn_args, mode):
    """mode: '--send=no' to simulate, '--build-only' to build unsigned XDR.
    Only a public key ever reaches the CLI."""
    cmd = [cfg.stellar, "contract", "invoke", "--id", contract,
           *cli_args(cfg, source_public)]
    cmd += [mode] if mode == "--build-only" else ["--send=no"]
    return cmd + ["--", fn, *fn_args]


def run(cmd, expect_ok=True):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if expect_ok and r.returncode != 0:
        raise Stop(f"command failed ({' '.join(cmd[:6])} ...): {r.stderr.strip()[-500:]}")
    return r


def wait_outcome(server, tx_hash, attempts=40, sleep=time.sleep):
    """SUCCESS or FAILED are outcomes; anything else after the bound is
    unknown, and unknown stops the run instead of retrying a write."""
    for _ in range(attempts):
        got = server.get_transaction(tx_hash)
        status = str(getattr(got.status, "value", got.status))
        if status in ("SUCCESS", "FAILED"):
            return got
        sleep(2)
    raise Stop(f"unknown outcome for {tx_hash}: read it back by hand; not retrying")


def extract_muxed_id(value):
    """to_muxed_id out of a token transfer event value (SDK SCVal or XDR)."""
    from stellar_sdk import xdr
    if isinstance(value, str):
        value = xdr.SCVal.from_xdr(value)
    if value.type != xdr.SCValType.SCV_MAP or value.map is None:
        return None
    for entry in value.map.sc_map:
        if entry.key.type == xdr.SCValType.SCV_SYMBOL and \
                entry.key.sym.sc_symbol.decode() == "to_muxed_id":
            return entry.val.u64.uint64
    return None


class Journey:
    def __init__(self, cfg):
        from stellar_sdk import SorobanServer
        self.cfg = cfg
        self.server = SorobanServer(cfg.rpc_url)
        self.keys = {}          # name -> Keypair; secrets never printed
        self.record = {"network_passphrase": cfg.network_passphrase,
                       "rpc_url": cfg.rpc_url, "transactions": {}, "bounds":
                       "testnet, controlled accounts, labelled mock price supplied "
                       "by the caller, TESTDOLLAR has no value, upgrade never executed"}

    # ----- signing and submission (the shipped dual-auth cure) -----
    def submit(self, envelope_xdr, source, label):
        from stellar_sdk import Address, InvokeHostFunction, TransactionEnvelope, xdr
        from stellar_sdk.auth import authorize_entry
        env = TransactionEnvelope.from_xdr(envelope_xdr.strip(), self.cfg.network_passphrase)
        if any(isinstance(op, InvokeHostFunction) for op in env.transaction.operations):
            # CLI --build-only can leave Soroban data unprepared (asset deploy
            # refused txMALFORMED, measured 2026-12-16); simulate/prepare here.
            env = self.server.prepare_transaction(env)
        valid_until = self.server.get_latest_ledger().sequence + 200
        by_public = {k.public_key: k for k in self.keys.values()}
        for op in env.transaction.operations:
            if not isinstance(op, InvokeHostFunction) or not op.auth:
                continue
            signed = []
            for entry in op.auth:
                cred = entry.credentials
                if cred.type == xdr.SorobanCredentialsType.SOROBAN_CREDENTIALS_SOURCE_ACCOUNT:
                    signed.append(entry)
                    continue
                inner = cred.address or cred.address_v2 or \
                    cred.address_with_delegates.address_credentials
                who = Address.from_xdr_sc_address(inner.address).address
                if who not in by_public:
                    raise Stop(f"{label}: auth entry for an account this run does not hold")
                signed.append(authorize_entry(entry, by_public[who], valid_until,
                                              self.cfg.network_passphrase))
            op.auth = signed
        env.sign(self.keys[source])     # the source alone signs the envelope
        sent = self.server.send_transaction(env)
        status = str(getattr(sent.status, "value", sent.status))
        if status == "ERROR":
            raise Stop(f"{label}: submission refused, known outcome, nothing included: "
                         f"{getattr(sent, 'error_result_xdr', None) or sent}")
        if status not in ("PENDING", "DUPLICATE"):
            raise Stop(f"{label}: submission status {status}; stopping, not retrying")
        got = wait_outcome(self.server, sent.hash)
        if str(getattr(got.status, "value", got.status)) != "SUCCESS":
            raise Stop(f"{label}: transaction {sent.hash} failed on chain")
        self.record["transactions"][label] = {"hash": sent.hash, "ledger": got.ledger}
        print(f"{label}: {sent.hash} ledger {got.ledger}")
        return got

    def build(self, cmd, source, label):
        return self.submit(run(cmd).stdout, source, label)

    def read(self, source, contract, fn, *fn_args):
        cmd = invoke_cmd(self.cfg, self.keys[source].public_key, contract, fn,
                         list(fn_args), "--send=no")
        return parse_cli(run(cmd).stdout)

    def invoke(self, source, contract, fn, label, *fn_args):
        """Simulate first, then build unsigned and sign here."""
        simulated = self.read(source, contract, fn, *fn_args)
        cmd = invoke_cmd(self.cfg, self.keys[source].public_key, contract, fn,
                         list(fn_args), "--build-only")
        self.build(cmd, source, label)
        return simulated

    # ----- pieces -----
    def accounts(self):
        from stellar_sdk import Keypair
        private = self.cfg.private
        private.mkdir(parents=True, exist_ok=True)
        os.chmod(private, 0o700)
        if (private / "keys.json").exists() or (private / "journey.json").exists():
            raise Stop("this private directory already holds a run; refusing a second")
        for name in ("admin", "seller", "refiner_a", "refiner_b"):
            self.keys[name] = Keypair.random()
        fd = os.open(private / "keys.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({n: k.secret for n, k in self.keys.items()}, f)
        self.record["accounts"] = {n: k.public_key for n, k in self.keys.items()}
        for name, k in self.keys.items():
            with urllib.request.urlopen(friendbot_request(
                    self.cfg.friendbot, k.public_key), timeout=60) as r:
                body = json.load(r)
            self.record["transactions"][f"friendbot-{name}"] = {"hash": body["hash"]}
            print(f"friendbot-{name}: {body['hash']}")
            for _ in range(30):   # RPC may lag Friendbot; sequence must be real
                try:
                    self.server.load_account(k.public_key); break
                except Exception:
                    time.sleep(2)
            else:
                raise Stop(f"friendbot-{name} funded but account unreadable; stopping")

    def signer(self, *args):
        return run(["cargo", "run", "-q", "--manifest-path",
                    str(ROOT / "tools/upgrade-signer/Cargo.toml"), "--", *args]).stdout.strip()

    def deploy_wasm(self, source, wasm, label, ctor_args):
        cfg, public = self.cfg, self.keys[source].public_key
        digest = hashlib.sha256(Path(wasm).read_bytes()).hexdigest()
        self.build([cfg.stellar, "contract", "upload", "--wasm", str(wasm),
                    "--optimize=false", *cli_args(cfg, public), "--build-only"],
                   source, f"{label}-wasm-upload")
        salt = secrets.token_hex(32)
        contract = parse_cli(run([cfg.stellar, "contract", "id", "wasm", "--salt", salt,
                                  *cli_args(cfg, public)]).stdout)
        self.build([cfg.stellar, "contract", "deploy", "--wasm", str(wasm),  # CLI 30.0.1 --build-only refuses --wasm-hash (measured)
                    
                    "--salt", salt, "--optimize=false", *cli_args(cfg, public),
                    "--build-only", *(["--", *ctor_args] if ctor_args else [])],
                   source, f"{label}-deploy")
        self.record.setdefault("wasm", {})[label] = digest
        return contract

    def trustline(self, name, asset):
        from stellar_sdk import TransactionBuilder
        account = self.server.load_account(self.keys[name].public_key)
        tx = (TransactionBuilder(account, self.cfg.network_passphrase)
              .append_change_trust_op(asset=asset).set_timeout(300).build())
        self.submit(tx.to_xdr(), name, f"trust-{name}")

    def run_journey(self):
        from stellar_sdk import Asset
        cfg = self.cfg
        self.accounts()
        seed = cfg.private / "ml-dsa.seed"
        pq_key = self.signer("keygen", "--key-file", str(seed))
        release = ROOT / "target/wasm32v1-none/release"
        wasms = {n: release / f for n, f in
                 [("mock", "controlled_mock_oracle.wasm"), ("payout", "payout_account.wasm"),
                  ("karatbid", "karatbid.wasm")]}
        for w in wasms.values():
            if not w.exists():
                raise Stop(f"missing {w}; run `stellar contract build` first")
        admin = self.keys["admin"].public_key
        seller = self.keys["seller"].public_key
        asset = Asset("TESTDOLLAR", admin)
        dollar = parse_cli(run([cfg.stellar, "contract", "id", "asset", "--asset",
                                f"TESTDOLLAR:{admin}", "--rpc-url", cfg.rpc_url,
                                "--network-passphrase", cfg.network_passphrase,
                                "--config-dir", str(cfg.private / "stellar-config")]).stdout)
        self.build([cfg.stellar, "contract", "asset", "deploy", "--asset",
                    f"TESTDOLLAR:{admin}", *cli_args(cfg, admin), "--build-only"],
                   "admin", "testdollar-sac-deploy")
        mock = self.deploy_wasm("admin", wasms["mock"], "mock", [])
        payout = self.deploy_wasm("seller", wasms["payout"], "payout", [])
        kb = self.deploy_wasm("admin", wasms["karatbid"], "karatbid", [])
        # v1 init is a separate call, so it happens immediately and the
        # config is read back: a front-run or a mismatch stops the run.
        self.invoke("admin", mock, "init", "mock-init",
                    "--admin", admin, "--reference_token", cfg.reference_token)
        self.invoke("seller", payout, "init", "payout-init", "--owner", seller)
        self.invoke("admin", kb, "init", "karatbid-init", "--admin", admin,
                    "--oracle", mock, "--reference_token", cfg.reference_token,
                    "--settlement_token", dollar, "--max_age_secs", "43200",
                    "--upgrade_pq_key", pq_key)
        config = self.read("admin", kb, "config")
        if (config.get("admin"), config.get("oracle"), config.get("settlement_token")) != \
                (admin, mock, dollar) or self.read("seller", payout, "owner") != seller:
            raise Stop("config or payout owner read-back is not this run's; stopping")
        self.record["contracts"] = {"karatbid": kb, "labelled_mock": mock,
                                    "payout_account": payout, "testdollar": dollar,
                                    "reference_token_id_only": cfg.reference_token}
        if self.read("admin", mock, "is_mock") is not True:
            raise Stop("mock does not label itself a mock")
        self.invoke("admin", mock, "set_price", "mock-set-price",
                    "--price", str(cfg.price_raw), "--timestamp", str(cfg.price_timestamp))
        for name in ("seller", "refiner_a", "refiner_b"):
            self.trustline(name, asset)
        # v1 has no counter and the W id is seller-chosen, so the W lot
        # goes first with id 1 and the lot actually created is verified.
        lot_id = 1
        w = run([sys.executable, str(ROOT / "scripts/muxed-w.py"), payout, str(lot_id)]).stdout.strip()
        made = self.invoke("seller", kb, "create_lot_with_payout", "create-lot-w",
                           "--seller", seller, "--payout", w,
                           "--batches", '[{"karat":18,"gross_mg":100000}]',
                           "--duration_secs", "86400")
        if made != lot_id:
            raise Stop(f"lot id moved ({made} != {lot_id}); stopping for a read-back")
        lot = self.read("seller", kb, "get_lot", "--lot_id", str(lot_id))
        expected = reference_value(cfg.price_raw, 18, 100_000)
        if int(lot["batches"][0]["reference"]) != expected or lot["payout_id"] != lot_id:
            raise Stop("lot read-back does not match the named convention or the W id")
        expiry = str(lot["expires_at"])
        offers = {}
        for name, who, bps, refining in [("offer-a", "refiner_a", 9500, 5_000_000_000),
                                         ("offer-b", "refiner_b", 9200, 500_000_000)]:
            offers[who] = self.invoke(
                who, kb, "place_offer", name, "--buyer", self.keys[who].public_key,
                "--lot_id", str(lot_id), "--batch_index", "0", "--payout_bps", str(bps),
                "--refining", str(refining), "--handling", "0", "--assay", "0",
                "--expires_at", expiry)
        best = self.read("seller", kb, "best_offer", "--lot_id", str(lot_id), "--batch_index", "0")
        if best != offers["refiner_b"]:
            raise Stop("the lower headline did not win on net at this price; stopping")
        net = int(self.read("seller", kb, "get_offer", "--offer_id", str(best))["net"])
        if net != net_of(expected, 9200, 500_000_000):
            raise Stop("winning net does not match the mirrored arithmetic")
        self.invoke("admin", dollar, "mint", "mint-testdollar-b",
                    "--to", self.keys["refiner_b"].public_key, "--amount", str(net))
        self.invoke("seller", kb, "accept_offer", "accept",
                    "--seller", seller, "--offer_id", str(best))
        # Dual authorisation: seller is the source, the buyer's address
        # auth entry is signed in `submit` with authorize_entry.
        settled = self.invoke("seller", kb, "settle", "settle", "--offer_id", str(best))
        if int(settled) != net:
            raise Stop("settle simulation did not return the exact net")
        self.invoke("seller", payout, "withdraw", "withdraw",
                    "--token", dollar, "--to", seller, "--amount", str(net))
        balances = {n: int(self.read("seller", dollar, "balance", "--id", a))
                    for n, a in [("seller", seller), ("payout", payout), ("karatbid", kb),
                                 ("refiner_b", self.keys["refiner_b"].public_key)]}
        if balances != {"seller": net, "payout": 0, "karatbid": 0, "refiner_b": 0}:
            raise Stop(f"final balances wrong: {balances}")
        # A duplicate settle must be refused in simulation (not included).
        dup = run(invoke_cmd(cfg, seller, kb, "settle", ["--offer_id", str(best)],
                             "--send=no"), expect_ok=False)
        if dup.returncode == 0:
            raise Stop("duplicate settle simulated clean; stopping")
        nonce = self.read("admin", kb, "upgrade_nonce")
        signature = self.signer("sign", "--key-file", str(seed), "--contract", kb,
                                "--wasm-hash", self.record["wasm"]["karatbid"],
                                "--nonce", str(nonce))
        self.invoke("admin", kb, "propose_upgrade", "propose-upgrade-ml-dsa",
                    "--wasm_hash", self.record["wasm"]["karatbid"], "--signature", signature)
        pending = self.read("admin", kb, "pending_upgrade")
        self.invoke("admin", kb, "cancel_upgrade", "cancel-upgrade")
        # The token's own W event, read from RPC by the settle ledger.
        from stellar_sdk.soroban_rpc import EventFilter
        ledger = self.record["transactions"]["settle"]["ledger"]
        events = self.server.get_events(start_ledger=ledger, end_ledger=ledger + 1,
                                        filters=[EventFilter(contract_ids=[dollar])]).events
        muxed = [extract_muxed_id(e.value) for e in events]
        if lot_id not in muxed:
            raise Stop(f"W transfer event id {lot_id} not found in RPC events {muxed}")
        self.record.update({"lot_id": lot_id, "w_payout": w, "reference": expected,
                            "offers": offers, "best_offer": best, "net": net,
                            "balances": balances, "pending_upgrade_seen": pending,
                            "to_muxed_id": lot_id,
                            "duplicate_settle": "refused in live-state simulation"})
        hashes = [t["hash"] for t in self.record["transactions"].values()]
        audit = run([sys.executable, str(ROOT / "scripts/ledger-ms-audit.py"),
                     "--horizon", cfg.horizon, *hashes]).stdout
        self.record["ms_audit"] = audit
        out = cfg.private / "journey.json"
        out.write_text(json.dumps(self.record, indent=2))
        print(audit)
        print(f"journey complete; record in {out}")


def self_test():
    # v1's recorded figures, as arithmetic fixtures only.
    assert reference_value(367_369_500_000, 18, 100_000) == 88_584_027_686
    assert net_of(88_584_027_686, 9500, 5_000_000_000) == 79_154_826_301
    assert net_of(88_584_027_686, 9200, 500_000_000) == 80_997_305_471
    assert parse_cli('"CB2UDVFQ"') == "CB2UDVFQ" and parse_cli("42") == 42
    assert parse_cli('{"net": "5"}') == {"net": "5"} and parse_cli("") is None
    try:
        check_private_dir(ROOT / "keys")
        raise AssertionError("private dir inside the repo accepted")
    except Stop:
        pass

    class Cfg:
        stellar, rpc_url, network_passphrase = "stellar", "https://rpc.example", TESTNET_PASSPHRASE
        private = Path("/tmp/karatbid-private")
    cmd = invoke_cmd(Cfg, "G" + "A" * 55, "C" + "A" * 55, "settle",
                     ["--offer_id", "2"], "--build-only")
    assert "--build-only" in cmd and cmd[-3:] == ["settle", "--offer_id", "2"]
    assert not any(a.startswith("S") and len(a) == 56 for a in cmd), "a secret shape in argv"
    sim = invoke_cmd(Cfg, "G" + "A" * 55, "C" + "A" * 55, "config", [], "--send=no")
    assert "--send=no" in sim and "--build-only" not in sim

    class Fake:
        def __init__(self, status): self.status = status
        def get_transaction(self, _h): return self
    assert wait_outcome(Fake("SUCCESS"), "h", sleep=lambda _: None).status == "SUCCESS"
    try:
        wait_outcome(Fake("NOT_FOUND"), "h", attempts=3, sleep=lambda _: None)
        raise AssertionError("unknown outcome did not stop")
    except Stop:
        pass
    try:
        from stellar_sdk import scval
        value = scval.to_map({scval.to_symbol("to_muxed_id"): scval.to_uint64(7)})
        assert extract_muxed_id(value) == 7
        assert extract_muxed_id(value.to_xdr()) == 7
        sdk = "stellar-sdk event shapes checked"
    except ImportError:
        sdk = "stellar-sdk not installed; event shape not checked here"
    req = friendbot_request("https://friendbot.example", "G" + "A" * 55)
    assert req.get_header("User-agent") == "KaratBid-journey/1.0"
    assert len(STEPS) == 10
    print(f"self-test ok: arithmetic, CLI shapes, private dir, unknown-outcome stop; {sdk}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--private-dir", help="caller-chosen directory outside the repo for keys")
    ap.add_argument("--execute", action="store_true", help="really run it on testnet")
    ap.add_argument("--dry-run", action="store_true", help="print the plan; no network")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--price-raw", type=int, help="dated 8-decimal USD per XAUM token, caller-supplied")
    ap.add_argument("--price-timestamp", type=int, help="that read's own unix timestamp")
    ap.add_argument("--reference-token", help="C... asset id the labelled mock answers for")
    ap.add_argument("--rpc-url", default="https://soroban-testnet.stellar.org")
    ap.add_argument("--horizon", default="https://horizon-testnet.stellar.org")
    ap.add_argument("--friendbot", default="https://friendbot.stellar.org")
    ap.add_argument("--network-passphrase", default=TESTNET_PASSPHRASE)
    ap.add_argument("--stellar", default="stellar")
    cfg = ap.parse_args()
    if cfg.self_test:
        return self_test()
    if not cfg.private_dir:
        ap.error("--private-dir is required")
    cfg.private = check_private_dir(cfg.private_dir)
    if cfg.dry_run or not cfg.execute:
        print("Dry run, no network, nothing signed. With --execute this run would:")
        for i, step in enumerate(STEPS, 1):
            print(f"  {i}. {step}")
        print(f"Keys and journey.json would live in {cfg.private} (700/600, never printed).")
        return
    if cfg.network_passphrase == "Public Global Stellar Network ; September 2015":
        raise Stop("this journey is a labelled-mock testnet script; it refuses mainnet")
    if not (cfg.price_raw and cfg.price_timestamp and cfg.reference_token):
        ap.error("--execute needs --price-raw, --price-timestamp and --reference-token "
                 "(a dated read the caller supplies; this script invents no price)")
    if abs(time.time() - cfg.price_timestamp) > 43_200:
        raise Stop("the supplied price is already outside the 43200-second age bound")
    Journey(cfg).run_journey()


if __name__ == "__main__":
    try:
        main()
    except Stop as e:
        print(f"stopped: {e}", file=sys.stderr)
        sys.exit(1)
