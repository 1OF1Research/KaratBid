#!/usr/bin/env python3
"""Judge-runnable KaratBid testnet journey, shipped rather than narrated.

What it does, only with --execute: fresh controlled testnet accounts funded
by Friendbot, a labelled controlled mock oracle seeded from a dated,
inspectable source record the caller supplies (scripts/live-reference.sh;
never invented here, never a live feed, never re-dated), a labelled
TESTDOLLAR asset contract (not USDT0, no value), the seller payout account
and KaratBid, each uploaded, deployed and initialised consecutively in the
same run (v1 init is a separate call: this script initialises immediately,
reads the whole config back, and stops if anyone else got there first),
the headline-flip lot first, paid to a muxed W address with seller-chosen
id 1, dual-authorisation settlement, owner withdraw, an ML-DSA upgrade
proposal made and cancelled (never executed), the exact W transfer event
read back from RPC, and the CAP-0088 millisecond audit over every
transaction hash. Results land in <private-dir>/journey.json, rewritten
after every transaction so a partial run is preserved as partial; keys
stay in that new private directory outside the tree (0700, files 0600),
are never printed, and never enter a command line: the Stellar CLI only
ever builds transactions for public keys (--build-only), and this script
signs them.

The dual-authorisation cure is in `submit`: Stellar CLI 30.0.1 `tx sign`
adds an envelope signature and leaves a non-source Soroban auth entry void
(measured 2026-12-16, TxBadAuthExtra, kept in TESTNET.md). Here every
address auth entry is signed with stellar-sdk `authorize_entry` by the
account it names, and only the source signs the envelope.

Safety shape, exactly: the named Stellar testnet only -- pinned passphrase,
RPC, Horizon and Friendbot endpoints, protocol 30 read from RPC and
Horizon, pinned XAUM identifier and release WASM sizes and digests, CLI
30.0.1, prerequisites and WASMs validated in preflight before any key
generation or Friendbot call, and the two nets recomputed from the source
record before funding (a tie or a flipped order stops the run with that
explanation; no timestamp is shopped for). Every contract invoke is
simulated (--send=no) before it is built; before signing, the built
envelope is checked against the intended source, single operation,
contract, function, exact arguments, authorisation tree (nested token
transfer included), asset, destination, amount and a fee bound, as far as
the SDK exposes those fields. An incremental private journal
(journal.jsonl, 0600) records each expected transaction hash before the
send and the observed outcome after it; an uncertain send is reconciled
by that exact hash and never blindly retried, and an outcome still
unknown after the bound stops the run. Committed lot and offer ids and
results are read from transaction metadata and state, never assumed from
simulation. CLI, HTTP and polling times are bounded. Named limits:
Friendbot chooses its own transaction, so its hash is known only from the
response; the CLI builds Soroban resource data, which is fee-bounded here
but not re-derived field by field; v1 initialisation is still a separate
call, so the interval is minimised and verified, not removed.

  python3 client/journey.py --self-test
  python3 client/journey.py --private-dir /new/path/outside/repo --dry-run \
      --source-record source-record.json
  python3 client/journey.py --private-dir /new/path/outside/repo --execute \
      --source-record source-record.json

Demonstrated 2026-12-16 in complete fresh controlled testnet runs
(TESTNET.md names which bytes ran which run); earlier failed attempts are
recorded there too. Honest boundary for later edits: the raw-reference
re-parse, chronology and skew bounds, fee/operation bound helper, journal
reconciliation and missing-history naming added after run 3 are covered by
the local self-tests below only. Run 3 did not demonstrate that changed
behaviour, and no later chain run is claimed here.

Prerequisites: stellar CLI 30.0.1, cargo, Python 3.10+ with
client/requirements.txt, and `stellar contract build` already run to the
pinned release digests below.
"""
import argparse, datetime, hashlib, importlib.util, json, os, re, secrets, shutil, subprocess
import sys, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTNET_PASSPHRASE = "Test SDF Network ; September 2015"
PUBLIC_PASSPHRASE = "Public Global Stellar Network ; September 2015"
RPC_URL = "https://soroban-testnet.stellar.org"
HORIZON_URL = "https://horizon-testnet.stellar.org"
FRIENDBOT_URL = "https://friendbot.stellar.org"
REFERENCE_RPC_URL = "https://mainnet.sorobanrpc.com"
PROTOCOL = 30
CLI_VERSION = "30.0.1"
SDK_VERSION = "17.0.2"
ORACLE_ID = "CBMGLKUQZVSAIL5CPDDAWSUY7MAKXISHMOZEVLMBUWBMFGHRJSR4WYRF"
REFERENCE_TOKEN = "CC2RBGYNCFBCVENIDL5BFBWPH4OUZM2UA3OD2K2N54GLMWCC4KWPVAGO"
MAX_AGE_SECS, MAX_FUTURE_SKEW, SETUP_RESERVE_SECS = 43_200, 300, 900
MAX_PRICE_RAW = 10_000_000_000_000
FEE_BOUND_STROOPS = 500_000_000   # testnet stroops; every built fee must fit
# label -> (release file, bytes, sha256). Other bytes are another program:
# the client refuses them rather than demonstrating something unreviewed.
WASMS = {
    "mock": ("controlled_mock_oracle.wasm", 3533,
             "272b115c110f70abfed70b1f2b994b8386dd89f27663b04c56dfcfa259e8a65f"),
    "payout": ("payout_account.wasm", 1712,
               "4944d0e6b39a97d6ddbbbfc4484026509e8d6688b55ff117b319d015c6a28fd5"),
    "karatbid": ("karatbid.wasm", 28488,
                 "9351e4b05307d1d57e187a0fed8cfa3df00c9fe88870f0df662993a07044462a"),
}
OFFERS = [("offer-a", "refiner_a", 9500, 5_000_000_000),
          ("offer-b", "refiner_b", 9200, 500_000_000)]
STEPS = [
    "preflight: pinned testnet, protocol, tools, WASM digests, source record, nets",
    "friendbot accounts (admin, seller, refiner_a, refiner_b)",
    "ML-DSA-44 keygen (seed only in the private directory)",
    "TESTDOLLAR asset contract; mock, payout, KaratBid each upload+deploy+init, config read back whole",
    "seed mock with the source record's dated price; trustlines; zero balances",
    "W lot first (seller-chosen id 1, committed id verified), headline-flip offers, best_offer",
    "mint exact winning net, accept, dual-authorisation settle, withdraw; balances at each step",
    "exact W transfer event, Sold/Settled, duplicate settle refused as Error(Contract, #28)",
    "ML-DSA message checked, proposal and cancel (never executed), nonce 0 to 1",
    "CAP-0088 millisecond audit over every hash; journey.json",
]


class Stop(Exception):
    pass


def reference_value(price_raw, karat, gross_mg):
    """The contract's named convention, mirrored to check its read-back."""
    return price_raw * gross_mg * karat * 10_000 // (24 * 311_034_768 * 10)


def net_of(reference, bps, deductions):
    return reference * bps // 10_000 - deductions


def strict_int(value, what):
    """An int, or a canonical decimal string. Never bool, never float."""
    if isinstance(value, bool) or isinstance(value, float):
        raise Stop(f"{what} is a {'boolean' if isinstance(value, bool) else 'float'}, "
                   "not an integer")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and re.fullmatch(r"-?(0|[1-9][0-9]*)", value):
        return int(value)
    raise Stop(f"{what} is not a strict integer: {value!r}")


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


def validate_new_private_dir(path):
    """A new directory, or an existing empty one. Anything else -- a file,
    a symlink, a directory with unrelated contents -- is refused before
    any permission is changed."""
    raw = Path(path).expanduser()
    if raw.is_symlink():
        raise Stop("private directory is a symlink; refusing")
    p = check_private_dir(path)
    if p.exists():
        if not p.is_dir():
            raise Stop("private directory path exists and is not a directory")
        if any(p.iterdir()):
            raise Stop("private directory already holds files; a run needs a "
                       "new, empty directory, and nothing here was touched")
    return p


def write_private(path, text):
    """0600 from creation, atomic replace, never a world-readable moment."""
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _reference_parser():
    """Load scripts/live-reference-check.py itself, hyphen and all, so the
    client re-runs the producer's parser rather than a second copy of it."""
    path = ROOT / "scripts/live-reference-check.py"
    spec = importlib.util.spec_from_file_location("karatbid_live_reference_check", path)
    if spec is None or spec.loader is None:
        raise Stop(f"cannot load the raw reference parser at {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_fee_operation_bounds(fee, operation_count, label):
    """One operation, a positive fee inside the named bound, strict types.
    A boolean or float fee is not an integer fee here."""
    if isinstance(fee, bool) or not isinstance(fee, int) or \
            isinstance(operation_count, bool) or not isinstance(operation_count, int):
        raise Stop(f"{label}: fee or operation count is mistyped")
    if operation_count != 1:
        raise Stop(f"{label}: {operation_count} operations, not one")
    if not 0 < fee <= FEE_BOUND_STROOPS:
        raise Stop(f"{label}: fee {fee} stroops outside the {FEE_BOUND_STROOPS} bound")
    return fee


def select_settle_event(events, tx_hash):
    """Exactly the matching retained event, with the gaps kept apart:
    missing history is not a mismatch, and neither is guessed around."""
    mine = [e for e in (events or []) if getattr(e, "transaction_hash", None) == tx_hash]
    if not mine:
        raise Stop("missing event history: no retained token event for the settle "
                   "transaction; expired or unretained history is a named gap, "
                   "not proof the historical receipt changed, and no state is "
                   "inferred from it")
    if len(mine) != 1:
        raise Stop(f"contradictory event history: {len(mine)} retained token events "
                   "for the settle transaction, not one")
    return mine[0]


def read_journal(path):
    entries = []
    for number, line in enumerate(Path(path).read_text().splitlines(), 1):
        if not line.strip():
            raise Stop(f"journal line {number} is empty; a partial journal is not reconciled")
        try:
            entry = json.loads(line)
        except json.JSONDecodeError as e:
            raise Stop(f"journal line {number} is not JSON ({e}); stopping") from e
        if not isinstance(entry, dict) or not isinstance(entry.get("event"), str):
            raise Stop(f"journal line {number} is not a named journal event")
        entries.append(entry)
    return entries


def reconcile_journal(entries, session=None, transactions=None):
    """Every journalled transaction intent has exactly one known end.

    An intent with no outcome, or an uncertain send with no outcome, is an
    interruption or unknown outcome: it stops fresh writes until the exact
    hash is reconciled, and it is never blindly retried. A refused
    submission and an on-chain outcome are different terminal records.
    When ``transactions`` is given, the successful outcomes of the named
    session must be exactly that label-to-hash set (Friendbot, whose hash
    the service chooses, is journalled separately and excluded by callers).
    """
    intents, terminal = {}, {}
    for entry in entries:
        kind = entry.get("event")
        if kind == "tx_intent":
            tx_hash, label = entry.get("expected_hash"), entry.get("label")
            if not isinstance(label, str) or not label or \
                    not isinstance(tx_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", tx_hash):
                raise Stop("journal transaction intent is missing its label or exact hash")
            if tx_hash in intents:
                raise Stop(f"journal repeats transaction intent {tx_hash}")
            intents[tx_hash] = entry
        elif kind in ("tx_outcome", "tx_refused"):
            tx_hash = entry.get("hash") if kind == "tx_outcome" else entry.get("expected_hash")
            if tx_hash not in intents:
                raise Stop(f"journal {kind} has no earlier intent for {tx_hash!r}")
            if tx_hash in terminal:
                raise Stop(f"journal gives {tx_hash} more than one terminal record")
            if entry.get("label") != intents[tx_hash]["label"]:
                raise Stop(f"journal terminal label moved for {tx_hash}")
            if kind == "tx_outcome" and entry.get("status") not in ("SUCCESS", "FAILED"):
                raise Stop(f"journal outcome for {tx_hash} is not a known status")
            terminal[tx_hash] = entry
        elif kind == "tx_send_uncertain":
            if entry.get("expected_hash") not in intents:
                raise Stop("journal uncertain send has no earlier intent")
    unresolved = [intents[h]["label"] for h in intents if h not in terminal]
    if unresolved:
        raise Stop("unresolved journal intent(s) " + ", ".join(sorted(unresolved)) +
                   ": an interruption or unknown outcome is reconciled by its exact "
                   "hash before any fresh write; not retrying")
    if transactions is not None:
        successful = {intents[h]["label"]: h for h, e in terminal.items()
                      if e.get("event") == "tx_outcome" and e.get("status") == "SUCCESS"
                      and (session is None or intents[h].get("session") == session)}
        recorded = {label: tx.get("hash") if isinstance(tx, dict) else None
                    for label, tx in transactions.items()}
        if successful != recorded:
            raise Stop(f"journal successful outcomes {successful} are not the recorded "
                       f"transactions {recorded}")
    return {"intents": len(intents), "terminal": len(terminal),
            "successful": sum(1 for e in terminal.values()
                              if e.get("event") == "tx_outcome"
                              and e.get("status") == "SUCCESS")}


def validate_source_record(data, ledger_time=None):
    """The dated record scripts/live-reference.sh prints, re-validated whole.

    The producer's own raw parser (scripts/live-reference-check.py) is
    re-run on the retained raw CLI output, and every value it derives --
    USD base, 8 decimals, resolution, price and observation timestamp --
    must equal the declared field. Empty, stale, contradictory or mistyped
    raw output is refused, as are declared integers carried as strings,
    booleans or floats. Chronology is explicit: the observation may be at
    most MAX_FUTURE_SKEW ahead of the read, the read at most that skew
    ahead of ledger time, the observation inside MAX_AGE_SECS at the read,
    and against ledger time inside the bound with setup time left over.
    Consistency of a saved read still cannot authenticate a mock seed.
    """
    if not isinstance(data, dict):
        raise Stop("source record is not a JSON object")
    want = {"oracle_id": ORACLE_ID, "reference_token": REFERENCE_TOKEN,
            "base": "USD", "rpc_url": REFERENCE_RPC_URL,
            "network_passphrase": PUBLIC_PASSPHRASE}
    for key, value in want.items():
        if data.get(key) != value:
            raise Stop(f"source record {key} is {data.get(key)!r}, not the pinned {value!r}")
    for key in ("decimals", "resolution_secs", "price_raw", "price_timestamp",
                "read_at_unix"):
        if isinstance(data.get(key), bool) or not isinstance(data.get(key), int):
            raise Stop(f"source record {key} is not a declared integer: {data.get(key)!r}")
    if data["decimals"] != 8:
        raise Stop("source record decimals are not the integer 8")
    resolution, price = data["resolution_secs"], data["price_raw"]
    ts, read_at = data["price_timestamp"], data["read_at_unix"]
    if resolution <= 0:
        raise Stop("source record resolution is not a positive integer")
    if not 0 < price <= MAX_PRICE_RAW:
        raise Stop("source record price outside the contract range")
    if ts <= 0 or read_at <= 0:
        raise Stop("source record timestamp or read time is zero")
    if "read_at_utc" in data and data["read_at_utc"] != datetime.datetime.fromtimestamp(
            read_at, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"):
        raise Stop("source record read_at_utc does not name read_at_unix")
    if "simulation_source_account" in data and not re.fullmatch(
            r"G[A-Z2-7]{55}", data["simulation_source_account"] or ""):
        raise Stop("source record simulation source is not a public account id")
    raw = data.get("raw_cli_output")
    if not isinstance(raw, dict) or set(raw) != {"base", "decimals", "resolution",
                                                 "lastprice", "lastprice_returncode"}:
        raise Stop("source record raw CLI output is empty, partial or carries "
                   "unexpected fields")
    if not all(isinstance(raw[k], str) and raw[k].strip()
               for k in ("base", "decimals", "resolution", "lastprice")) or \
            isinstance(raw["lastprice_returncode"], bool) or \
            not isinstance(raw["lastprice_returncode"], int):
        raise Stop("source record raw CLI output is empty or mistyped")
    try:
        parsed_price, parsed_ts, parsed_resolution = _reference_parser().validate(
            raw["base"], raw["decimals"], raw["resolution"], raw["lastprice"],
            raw["lastprice_returncode"], read_at, MAX_AGE_SECS)
    except SystemExit as e:
        raise Stop(f"raw reference output refused on re-parse: {e}") from e
    if (parsed_price, parsed_ts, parsed_resolution) != (price, ts, resolution):
        raise Stop(f"declared price/timestamp/resolution {(price, ts, resolution)} "
                   f"contradict the re-parsed raw output "
                   f"{(parsed_price, parsed_ts, parsed_resolution)}")
    # The parser has already bound observation against read (skew and age);
    # name the same chronology here so a reader need not chase it.
    if ts > read_at + MAX_FUTURE_SKEW or read_at - ts > MAX_AGE_SECS:
        raise Stop("observation and read times are out of chronology")
    if ledger_time is not None:
        if isinstance(ledger_time, bool) or not isinstance(ledger_time, int):
            raise Stop("ledger time is not an integer")
        if read_at > ledger_time + MAX_FUTURE_SKEW:
            raise Stop(f"read time {read_at} is more than {MAX_FUTURE_SKEW}s ahead "
                       f"of ledger time {ledger_time}")
        if ledger_time - read_at > MAX_AGE_SECS:
            raise Stop(f"source record was read {ledger_time - read_at}s before ledger "
                       "time; take a fresh dated read, never re-date this one")
        if ts > ledger_time + MAX_FUTURE_SKEW:
            raise Stop(f"price timestamp {ts} is more than {MAX_FUTURE_SKEW}s ahead "
                       f"of ledger time {ledger_time}")
        if ledger_time - ts > MAX_AGE_SECS - SETUP_RESERVE_SECS:
            raise Stop(f"price age at ledger time is {ledger_time - ts}s; the bound "
                       f"is {MAX_AGE_SECS}s with {SETUP_RESERVE_SECS}s kept for setup. "
                       "Take a fresh dated read; never re-date this one")
    return {**data, "price_raw": price, "price_timestamp": ts,
            "resolution_secs": resolution, "read_at_unix": read_at}

def intended_nets(price_raw):
    """Both nets and the ordering, before funding. A genuine new price can
    tie or flip the synthetic pair; that stops the run, explained."""
    reference = reference_value(price_raw, 18, 100_000)
    nets = {who: net_of(reference, bps, refining) for _, who, bps, refining in OFFERS}
    if min(nets.values()) <= 0:
        raise Stop(f"a quoted net is not positive at this price: {nets}")
    if nets["refiner_a"] == nets["refiner_b"]:
        raise Stop(f"the two synthetic offers tie at {nets['refiner_a']} at this "
                   "dated price, so this run cannot demonstrate the headline "
                   "reversal; stopping rather than shopping for a timestamp")
    if nets["refiner_b"] < nets["refiner_a"]:
        raise Stop(f"the 95 percent offer nets more ({nets['refiner_a']} against "
                   f"{nets['refiner_b']}) at this dated price, so the order has "
                   "flipped and this run cannot demonstrate the headline "
                   "reversal; stopping rather than shopping for a timestamp")
    return reference, nets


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


def run(cmd, expect_ok=True, timeout=120):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Stop(f"command timed out after {timeout}s: {' '.join(cmd[:6])} ...")
    except FileNotFoundError:
        raise Stop(f"command not found: {cmd[0]}")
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
    raise Stop(f"unknown outcome for {tx_hash}: reconcile by this exact hash "
               "before any fresh attempt; not retrying")


def decode_scval(value):
    """An SCVal as plain Python: addresses as strkeys, bytes as hex."""
    from stellar_sdk import Address, xdr
    if isinstance(value, str):
        value = xdr.SCVal.from_xdr(value)
    t, T = value.type, xdr.SCValType
    if t == T.SCV_BOOL:
        return value.b
    if t == T.SCV_VOID:
        return None
    if t == T.SCV_U32:
        return value.u32.uint32
    if t == T.SCV_I32:
        return value.i32.int32
    if t == T.SCV_U64:
        return value.u64.uint64
    if t == T.SCV_I64:
        return value.i64.int64
    if t == T.SCV_U128:
        return (value.u128.hi.uint64 << 64) | value.u128.lo.uint64
    if t == T.SCV_I128:
        return (value.i128.hi.int64 << 64) | value.i128.lo.uint64
    if t == T.SCV_BYTES:
        return value.bytes.sc_bytes.hex()
    if t == T.SCV_STRING:
        return value.str.sc_string.decode()
    if t == T.SCV_SYMBOL:
        return value.sym.sc_symbol.decode()
    if t == T.SCV_VEC:
        return [decode_scval(v) for v in value.vec.sc_vec]
    if t == T.SCV_MAP:
        return {decode_scval(e.key): decode_scval(e.val) for e in value.map.sc_map}
    if t == T.SCV_ADDRESS:
        return Address.from_xdr_sc_address(value.address).address
    raise Stop(f"unhandled SCVal type {t} in an intent or result check")


def extract_muxed_id(value):
    decoded = decode_scval(value)
    return decoded.get("to_muxed_id") if isinstance(decoded, dict) else None


def rpc_call(url, method, timeout=30):
    req = urllib.request.Request(
        url, data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": method}).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "KaratBid-journey/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = json.load(r)
    if "result" not in body:
        raise Stop(f"RPC {method} answered without a result: {str(body)[:200]}")
    return body["result"]


def preflight(cfg, source=None):
    """Actual checks, each named, before keys or Friendbot. Returns
    (items, facts); an item is (name, ok, detail). Read-only network."""
    items, facts = [], {}

    def item(name, fn):
        try:
            detail = fn()
            items.append((name, True, detail or "ok"))
        except Exception as e:                      # a failed check is a result
            items.append((name, False, str(e)))

    def endpoints():
        want = {"rpc_url": RPC_URL, "horizon": HORIZON_URL,
                "friendbot": FRIENDBOT_URL, "network_passphrase": TESTNET_PASSPHRASE}
        for key, value in want.items():
            if getattr(cfg, key) != value:
                raise Stop(f"{key} is {getattr(cfg, key)!r}; only the pinned {value!r}")
        return "pinned testnet passphrase, RPC, Horizon, Friendbot"
    item("endpoints", endpoints)

    def network():
        net = rpc_call(RPC_URL, "getNetwork")
        if net.get("passphrase") != TESTNET_PASSPHRASE or net.get("protocolVersion") != PROTOCOL:
            raise Stop(f"RPC network is {net}, not the named testnet at protocol {PROTOCOL}")
        if str(net.get("friendbotUrl", "")).rstrip("/") != FRIENDBOT_URL:
            raise Stop(f"RPC friendbotUrl is {net.get('friendbotUrl')!r}")
        latest = rpc_call(RPC_URL, "getLatestLedger")
        if latest.get("protocolVersion") != PROTOCOL:
            raise Stop(f"latest ledger protocol {latest.get('protocolVersion')}")
        req = urllib.request.Request(HORIZON_URL + "/",
                                     headers={"User-Agent": "KaratBid-journey/1.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            horizon = json.load(r)
        if horizon.get("network_passphrase") != TESTNET_PASSPHRASE or \
                horizon.get("current_protocol_version") != PROTOCOL:
            raise Stop("Horizon is not the named testnet at the intended protocol")
        facts["ledger"] = strict_int(latest["sequence"], "ledger sequence")
        facts["ledger_time"] = strict_int(latest["closeTime"], "ledger close time")
        return (f"RPC and Horizon agree: testnet, protocol {PROTOCOL}, "
                f"ledger {facts['ledger']} close {facts['ledger_time']}")
    item("network (read-only)", network)

    def tools():
        if sys.version_info < (3, 10):
            raise Stop("Python 3.10+ required")
        version = run([cfg.stellar, "--version"], timeout=30).stdout.splitlines()[0]
        if not version.startswith(f"stellar {CLI_VERSION} "):
            raise Stop(f"stellar CLI is {version!r}, not {CLI_VERSION}")
        if not shutil.which("cargo"):
            raise Stop("cargo not found (the ML-DSA signer needs it)")
        run(["cargo", "--version"], timeout=30)
        from importlib.metadata import version as pkg_version
        if pkg_version("stellar-sdk") != SDK_VERSION:
            raise Stop(f"stellar-sdk is {pkg_version('stellar-sdk')}, not {SDK_VERSION}")
        for rel in ("tools/upgrade-signer/Cargo.toml", "scripts/muxed-w.py",
                    "scripts/ledger-ms-audit.py"):
            if not (ROOT / rel).exists():
                raise Stop(f"missing {rel}")
        return f"stellar {CLI_VERSION}, cargo, stellar-sdk {SDK_VERSION}, signer and scripts"
    item("prerequisites", tools)

    def wasms():
        release = ROOT / "target/wasm32v1-none/release"
        for label, (name, size, digest) in WASMS.items():
            path = release / name
            if not path.exists():
                raise Stop(f"missing {path}; run `stellar contract build` first")
            data = path.read_bytes()
            if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
                raise Stop(f"{label} WASM is {len(data)} bytes "
                           f"{hashlib.sha256(data).hexdigest()}, not the pinned "
                           f"{size} bytes {digest}; other bytes need their own review")
        return "all three release WASMs at their pinned sizes and digests"
    item("WASM digests", wasms)

    item("private directory", lambda: f"{validate_new_private_dir(cfg.private)} "
                                       "is new or empty, outside the tree")
    if source is None:
        items.append(("source record and nets", False,
                      "not checked: no --source-record supplied"))
    else:
        def record():
            checked = validate_source_record(source, facts.get("ledger_time"))
            if "ledger_time" not in facts:
                raise Stop("ledger time unread, so price bounds could not be checked")
            reference, nets = intended_nets(checked["price_raw"])
            facts.update({"source": checked, "reference": reference, "nets": nets})
            return (f"dated price {checked['price_raw']} at {checked['price_timestamp']} "
                    f"inside bounds against ledger time; reference {reference}, "
                    f"nets A {nets['refiner_a']} B {nets['refiner_b']}, B ahead")
        item("source record and nets", record)
    return items, facts


class Journey:
    def __init__(self, cfg):
        from stellar_sdk import SorobanServer
        from stellar_sdk.client.requests_client import RequestsClient
        self.cfg = cfg
        # Bounded reads, and no transport retry under a send: an uncertain
        # outcome is reconciled by hash here, never re-sent by a library.
        self.server = SorobanServer(cfg.rpc_url, client=RequestsClient(
            num_retries=0, request_timeout=30, post_timeout=30.0))
        self.keys = {}          # name -> Keypair; secrets never printed
        self.journal_path = None
        self.journal_session = secrets.token_hex(8)
        self.record_path = None
        self.record = {"network_passphrase": cfg.network_passphrase,
                       "rpc_url": cfg.rpc_url, "status": "incomplete",
                       "transactions": {}, "bounds":
                       "testnet, controlled accounts, labelled mock from a dated "
                       "source record, TESTDOLLAR has no value, upgrade never executed"}

    # ----- private journal and partial record -----
    def journal(self, event, **fields):
        if self.journal_path is None:
            return
        fd = os.open(self.journal_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "a") as f:
            f.write(json.dumps({"at_unix": int(time.time()), "session": self.journal_session,
                                "event": event, **fields}) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def save_record(self):
        if self.record_path is not None:
            write_private(self.record_path,
                          json.dumps(self.record, indent=2) + "\n")

    # ----- intent checks, before signing -----
    def _invocation(self, inv):
        from stellar_sdk import Address
        fn = inv.function.contract_fn
        if fn is None:
            raise Stop("an authorisation entry is not a contract function")
        return {"contract": Address.from_xdr_sc_address(fn.contract_address).address,
                "function": fn.function_name.sc_symbol.decode(),
                "args": [decode_scval(a) for a in fn.args],
                "nested": [self._invocation(x) for x in inv.sub_invocations]}

    def check_intent(self, env, source, label, expect):
        from stellar_sdk import Address, ChangeTrust, ExtendFootprintTTL, InvokeHostFunction, xdr
        tx = env.transaction
        if tx.source.account_id != self.keys[source].public_key:
            raise Stop(f"{label}: envelope source is not this run's {source}")
        check_fee_operation_bounds(tx.fee, len(tx.operations), label)
        if expect is None:
            return {"fee_stroops": tx.fee, "intent": "source, one operation, fee bound"}
        op, kind = tx.operations[0], expect["kind"]
        summary = {"fee_stroops": tx.fee, "kind": kind}
        if kind == "trustline":
            if not isinstance(op, ChangeTrust) or op.asset.code != "TESTDOLLAR" or \
                    op.asset.issuer != expect["issuer"]:
                raise Stop(f"{label}: not a TESTDOLLAR trustline to this run's issuer")
            return summary
        if kind == "extend":
            if not isinstance(op, ExtendFootprintTTL) or op.extend_to != expect["ledgers"]:
                raise Stop(f"{label}: not a TTL extension to {expect['ledgers']} ledgers")
            footprint = tx.soroban_data.resources.footprint
            keys = {k.to_xdr() for k in list(footprint.read_only) + list(footprint.read_write)}
            if expect.get("ledger_key_xdr") and expect["ledger_key_xdr"] not in keys:
                raise Stop(f"{label}: the intended ledger entry is not in the footprint")
            return summary
        if not isinstance(op, InvokeHostFunction):
            raise Stop(f"{label}: operation is not a host function")
        hf = op.host_function
        if kind == "upload":
            if hf.type != xdr.HostFunctionType.HOST_FUNCTION_TYPE_UPLOAD_CONTRACT_WASM or \
                    hashlib.sha256(hf.wasm).hexdigest() != expect["digest"]:
                raise Stop(f"{label}: uploaded bytes are not the pinned WASM")
        elif kind == "deploy":
            create = hf.create_contract
            pre = create.contract_id_preimage.from_address if create else None
            if pre is None or \
                    Address.from_xdr_sc_address(pre.address).address != self.keys[source].public_key or \
                    pre.salt.uint256.hex() != expect["salt"] or \
                    create.executable.wasm_hash.hash.hex() != expect["digest"]:
                raise Stop(f"{label}: deploy preimage, salt or WASM hash moved")
        elif kind == "sac":
            create = hf.create_contract
            asset = create.contract_id_preimage.from_asset if create else None
            a12 = asset.alpha_num12 if asset else None
            issuer = Address.from_xdr_sc_address(xdr.SCAddress(
                type=xdr.SCAddressType.SC_ADDRESS_TYPE_ACCOUNT,
                account_id=a12.issuer)).address if a12 else None
            if a12 is None or a12.asset_code.asset_code12.rstrip(b"\0") != b"TESTDOLLAR" or \
                    issuer != expect["issuer"] or create.executable.wasm_hash is not None:
                raise Stop(f"{label}: not this run's TESTDOLLAR asset contract")
        elif kind == "invoke":
            call = hf.invoke_contract
            if call is None:
                raise Stop(f"{label}: host function is not a contract invoke")
            got = {"contract": Address.from_xdr_sc_address(call.contract_address).address,
                   "function": call.function_name.sc_symbol.decode(),
                   "args": [decode_scval(a) for a in call.args]}
            want = {"contract": expect["contract"], "function": expect["function"],
                    "args": expect["args"]}
            if got != want:
                raise Stop(f"{label}: built call {got} is not the intended {want}")
            by_public = {k.public_key: n for n, k in self.keys.items()}
            trees = []
            for entry in op.auth or []:
                cred = entry.credentials
                if cred.type == xdr.SorobanCredentialsType.SOROBAN_CREDENTIALS_SOURCE_ACCOUNT:
                    who = "source"
                else:
                    inner = cred.address or cred.address_v2 or \
                        cred.address_with_delegates.address_credentials
                    who = by_public.get(Address.from_xdr_sc_address(inner.address).address)
                    if who is None:
                        raise Stop(f"{label}: auth entry for an account this run does not hold")
                trees.append({"account": who, **self._invocation(entry.root_invocation)})
            want_trees = [{"account": who, **want, "nested": nested}
                          for who, nested in expect.get("auth", [("source", [])])]
            if sorted(trees, key=lambda t: t["account"]) != \
                    sorted(want_trees, key=lambda t: t["account"]):
                raise Stop(f"{label}: authorisation tree {trees} is not the intended {want_trees}")
            summary.update({"contract": got["contract"], "function": got["function"]})
        else:
            raise Stop(f"{label}: unknown intent kind {kind}")
        return summary

    # ----- signing and submission (the shipped dual-auth cure) -----
    def submit(self, envelope_xdr, source, label, expect=None):
        from stellar_sdk import (Address, ExtendFootprintTTL, InvokeHostFunction,
                                 RestoreFootprint, TransactionEnvelope, xdr)
        from stellar_sdk.auth import authorize_entry
        if self.journal_path is not None and Path(self.journal_path).exists():
            reconcile_journal(read_journal(self.journal_path))
        env = TransactionEnvelope.from_xdr(envelope_xdr.strip(), self.cfg.network_passphrase)
        if any(isinstance(op, (InvokeHostFunction, ExtendFootprintTTL, RestoreFootprint))
               for op in env.transaction.operations):
            # CLI --build-only can leave Soroban data unprepared (asset deploy
            # refused txMALFORMED and a TTL extension built at a 100-stroop fee
            # refused at submission, both measured 2026-12-16); prepare here.
            env = self.server.prepare_transaction(env)
        summary = self.check_intent(env, source, label, expect)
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
        expected_hash = env.hash().hex()
        self.journal("tx_intent", label=label, expected_hash=expected_hash,
                     source=self.keys[source].public_key, **summary)
        try:
            sent = self.server.send_transaction(env)
        except Exception as e:          # uncertain: reconcile by hash, no retry
            self.journal("tx_send_uncertain", label=label, expected_hash=expected_hash,
                         error=type(e).__name__)
            got = wait_outcome(self.server, expected_hash)
            return self._outcome(label, expected_hash, got)
        if sent.hash != expected_hash:
            raise Stop(f"{label}: RPC named hash {sent.hash}, not the journalled "
                       f"{expected_hash}; stopping")
        status = str(getattr(sent.status, "value", sent.status))
        if status == "ERROR":
            self.journal("tx_refused", label=label, expected_hash=expected_hash)
            raise Stop(f"{label}: submission refused, known outcome, nothing included: "
                       f"{getattr(sent, 'error_result_xdr', None) or sent}")
        if status not in ("PENDING", "DUPLICATE"):
            self.journal("tx_send_uncertain", label=label, expected_hash=expected_hash,
                         status=status)
            got = wait_outcome(self.server, expected_hash)
            return self._outcome(label, expected_hash, got)
        return self._outcome(label, expected_hash, wait_outcome(self.server, expected_hash))

    def _outcome(self, label, tx_hash, got):
        status = str(getattr(got.status, "value", got.status))
        self.journal("tx_outcome", label=label, hash=tx_hash, status=status,
                     ledger=getattr(got, "ledger", None))
        if status != "SUCCESS":
            raise Stop(f"{label}: transaction {tx_hash} failed on chain")
        self.record["transactions"][label] = {
            "hash": tx_hash, "ledger": got.ledger,
            "ledger_close_unix": getattr(got, "create_at", None)}
        self.save_record()
        print(f"{label}: {tx_hash} ledger {got.ledger}")
        return got

    def committed_return(self, got, label):
        """The return value the network committed, not the simulation's."""
        from stellar_sdk import xdr
        meta = xdr.TransactionMeta.from_xdr(got.result_meta_xdr)
        body = meta.v4 if meta.v == 4 else meta.v3 if meta.v == 3 else None
        if body is None or body.soroban_meta is None:
            raise Stop(f"{label}: no Soroban return value in committed metadata")
        return decode_scval(body.soroban_meta.return_value)

    def build(self, cmd, source, label, expect=None):
        return self.submit(run(cmd).stdout, source, label, expect)

    def read(self, source, contract, fn, *fn_args):
        cmd = invoke_cmd(self.cfg, self.keys[source].public_key, contract, fn,
                         list(fn_args), "--send=no")
        return parse_cli(run(cmd, timeout=60).stdout)

    def invoke(self, source, contract, fn, label, *fn_args, args=None, auth=None):
        """Simulate first, build unsigned, check intent, sign here, and
        return the committed result. args is the exact intended argument
        list as plain Python; without it the call is not sent."""
        if args is None:
            raise Stop(f"{label}: no intended arguments named; refusing to sign blind")
        self.read(source, contract, fn, *fn_args)
        cmd = invoke_cmd(self.cfg, self.keys[source].public_key, contract, fn,
                         list(fn_args), "--build-only")
        expect = {"kind": "invoke", "contract": contract, "function": fn, "args": args}
        if auth is not None:
            expect["auth"] = auth
        return self.committed_return(self.build(cmd, source, label, expect), label)

    # ----- pieces -----
    def accounts(self):
        from stellar_sdk import Keypair
        private = self.cfg.private
        private.mkdir(parents=True, exist_ok=True)
        os.chmod(private, 0o700)
        self.journal_path = private / "journal.jsonl"
        self.record_path = private / "journey.json"
        for name in ("admin", "seller", "refiner_a", "refiner_b"):
            self.keys[name] = Keypair.random()
        if len({k.public_key for k in self.keys.values()}) != 4:
            raise Stop("the four controlled roles are not distinct")
        fd = os.open(private / "keys.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({n: k.secret for n, k in self.keys.items()}, f)
        self.record["accounts"] = {n: k.public_key for n, k in self.keys.items()}
        self.journal("accounts", accounts=self.record["accounts"])
        self.save_record()
        for name, k in self.keys.items():
            # Friendbot chooses its own transaction: the intent is journalled
            # first, the hash only exists in its response. An uncertain
            # response stops the run for a read-back, never a second ask.
            self.journal("friendbot_intent", account=name, public_key=k.public_key)
            try:
                with urllib.request.urlopen(friendbot_request(
                        self.cfg.friendbot, k.public_key), timeout=60) as r:
                    body = json.load(r)
            except Exception as e:
                raise Stop(f"friendbot-{name} outcome uncertain ({type(e).__name__}); "
                           "read the account back before any fresh attempt")
            self.record["transactions"][f"friendbot-{name}"] = {"hash": body["hash"]}
            self.journal("friendbot_outcome", account=name, hash=body["hash"])
            self.save_record()
            print(f"friendbot-{name}: {body['hash']}")
            for _ in range(30):   # RPC may lag Friendbot; sequence must be real
                try:
                    self.server.load_account(k.public_key); break
                except Exception:
                    time.sleep(2)
            else:
                raise Stop(f"friendbot-{name} funded but account unreadable; stopping")

    def signer(self, *args):
        return run(["cargo", "run", "-q", "--locked", "--manifest-path",
                    str(ROOT / "tools/upgrade-signer/Cargo.toml"), "--", *args],
                   timeout=600).stdout.strip()

    def deploy_wasm(self, source, label):
        cfg, public = self.cfg, self.keys[source].public_key
        name, _, digest = WASMS[label]
        wasm = ROOT / "target/wasm32v1-none/release" / name
        self.build([cfg.stellar, "contract", "upload", "--wasm", str(wasm),
                    "--optimize=false", *cli_args(cfg, public), "--build-only"],
                   source, f"{label}-wasm-upload", {"kind": "upload", "digest": digest})
        salt = secrets.token_hex(32)
        contract = parse_cli(run([cfg.stellar, "contract", "id", "wasm", "--salt", salt,
                                  *cli_args(cfg, public)], timeout=60).stdout)
        self.build([cfg.stellar, "contract", "deploy", "--wasm", str(wasm),  # CLI 30.0.1 --build-only refuses --wasm-hash (measured)
                    "--salt", salt, "--optimize=false", *cli_args(cfg, public),
                    "--build-only"], source, f"{label}-deploy",
                   {"kind": "deploy", "digest": digest, "salt": salt})
        self.record.setdefault("wasm", {})[label] = digest
        self.save_record()
        return contract

    def trustline(self, name, asset):
        from stellar_sdk import TransactionBuilder
        account = self.server.load_account(self.keys[name].public_key)
        tx = (TransactionBuilder(account, self.cfg.network_passphrase)
              .append_change_trust_op(asset=asset).set_timeout(300).build())
        self.submit(tx.to_xdr(), name, f"trust-{name}",
                    {"kind": "trustline", "issuer": asset.issuer})

    def balances(self, dollar, where):
        got = {n: strict_int(self.read("seller", dollar, "balance", "--id", a),
                             f"{n} balance") for n, a in where.items()}
        return got

    def run_journey(self, facts):
        from stellar_sdk import Asset
        cfg, source = self.cfg, facts["source"]
        price, price_ts = source["price_raw"], source["price_timestamp"]
        self.record.update({"source_record": source,
                            "preflight_ledger": facts["ledger"],
                            "preflight_ledger_time": facts["ledger_time"]})
        self.accounts()
        self.journal("preflight", ledger=facts["ledger"], ledger_time=facts["ledger_time"],
                     price_raw=price, price_timestamp=price_ts)
        seed = cfg.private / "ml-dsa.seed"
        pq_key = self.signer("keygen", "--key-file", str(seed)).lower()
        os.chmod(seed, 0o600)
        if not re.fullmatch(r"[0-9a-f]{2624}", pq_key):
            raise Stop("ML-DSA verifying key is not 1312 bytes of hex")
        admin = self.keys["admin"].public_key
        seller = self.keys["seller"].public_key
        asset = Asset("TESTDOLLAR", admin)
        dollar = parse_cli(run([cfg.stellar, "contract", "id", "asset", "--asset",
                                f"TESTDOLLAR:{admin}", "--rpc-url", cfg.rpc_url,
                                "--network-passphrase", cfg.network_passphrase,
                                "--config-dir", str(cfg.private / "stellar-config")],
                               timeout=60).stdout)
        self.build([cfg.stellar, "contract", "asset", "deploy", "--asset",
                    f"TESTDOLLAR:{admin}", *cli_args(cfg, admin), "--build-only"],
                   "admin", "testdollar-sac-deploy", {"kind": "sac", "issuer": admin})
        if self.read("admin", dollar, "symbol") != "TESTDOLLAR" or \
                self.read("admin", dollar, "decimals") != 7:
            raise Stop("settlement token is not labelled TESTDOLLAR at 7 decimals")
        # v1 init is a separate call, so each contract is uploaded, deployed
        # and initialised consecutively, then read back whole: a front-run
        # or a mismatch stops the run.
        mock = self.deploy_wasm("admin", "mock")
        self.invoke("admin", mock, "init", "mock-init",
                    "--admin", admin, "--reference_token", REFERENCE_TOKEN,
                    args=[admin, REFERENCE_TOKEN])
        if self.read("admin", mock, "is_mock") is not True or \
                self.read("admin", mock, "base") != {"Other": "USD"} or \
                self.read("admin", mock, "decimals") != 8:
            raise Stop("mock does not label itself a mock at USD, 8 decimals")
        payout = self.deploy_wasm("seller", "payout")
        self.invoke("seller", payout, "init", "payout-init", "--owner", seller,
                    args=[seller])
        if self.read("seller", payout, "owner") != seller:
            raise Stop("payout owner read-back is not this run's seller")
        kb = self.deploy_wasm("admin", "karatbid")
        self.invoke("admin", kb, "init", "karatbid-init", "--admin", admin,
                    "--oracle", mock, "--reference_token", REFERENCE_TOKEN,
                    "--settlement_token", dollar, "--max_age_secs", str(MAX_AGE_SECS),
                    "--upgrade_pq_key", pq_key,
                    args=[admin, mock, REFERENCE_TOKEN, dollar, MAX_AGE_SECS, pq_key])
        config = self.read("admin", kb, "config")
        want_config = {"admin": admin, "oracle": mock, "reference_token": REFERENCE_TOKEN,
                       "settlement_token": dollar, "max_age_secs": MAX_AGE_SECS,
                       "upgrade_pq_key": pq_key}
        got_config = {**config, "max_age_secs": strict_int(config.get("max_age_secs"),
                                                           "max_age_secs"),
                      "upgrade_pq_key": str(config.get("upgrade_pq_key", "")).lower()}
        if got_config != want_config:
            raise Stop("whole config read-back is not this run's; stopping")
        self.record["contracts"] = {"karatbid": kb, "labelled_mock": mock,
                                    "payout_account": payout, "testdollar": dollar,
                                    "reference_token_id_only": REFERENCE_TOKEN}
        self.record["config_read_back"] = {k: v for k, v in want_config.items()
                                           if k != "upgrade_pq_key"}
        self.record["upgrade_pq_key_sha256"] = hashlib.sha256(bytes.fromhex(pq_key)).hexdigest()
        self.save_record()
        self.invoke("admin", mock, "set_price", "mock-set-price",
                    "--price", str(price), "--timestamp", str(price_ts),
                    args=[price, price_ts])
        live = self.read("admin", kb, "live_reference")
        if (strict_int(live["price"], "live price"), strict_int(live["timestamp"], "live ts")) \
                != (price, price_ts):
            raise Stop("live_reference is not the dated source record")
        for name in ("seller", "refiner_a", "refiner_b"):
            self.trustline(name, asset)
        where = {"refiner_a": self.keys["refiner_a"].public_key,
                 "refiner_b": self.keys["refiner_b"].public_key, "seller": seller,
                 "payout": payout, "karatbid": kb}
        before = self.balances(dollar, where)
        if any(before.values()):
            raise Stop(f"balances before mint are not all zero: {before}")
        # v1 has no counter and the W id is seller-chosen, so the W lot
        # goes first with id 1 and the committed id is verified.
        w = run([sys.executable, str(ROOT / "scripts/muxed-w.py"), payout, "1"],
                timeout=30).stdout.strip()
        lot_id = self.invoke("seller", kb, "create_lot_with_payout", "create-lot-w",
                             "--seller", seller, "--payout", w,
                             "--batches", '[{"karat":18,"gross_mg":100000}]',
                             "--duration_secs", "86400",
                             args=[seller, w, [{"gross_mg": 100_000, "karat": 18}], 86_400])
        if lot_id != 1:
            raise Stop(f"committed lot id {lot_id!r} is not the W id 1; stopping, "
                       "the partial record stands")
        lot = self.read("seller", kb, "get_lot", "--lot_id", "1")
        expected, nets = facts["reference"], facts["nets"]
        batch = lot["batches"][0]
        if (lot["seller"], lot["payout"], lot["payout_id"], lot["payout_strkey"],
                strict_int(lot["snapshot_price_raw"], "snapshot"), lot["snapshot_timestamp"],
                lot["cancelled"], len(lot["batches"]), batch["karat"], batch["gross_mg"],
                strict_int(batch["reference"], "reference"), batch["status"]) != \
                (seller, payout, 1, w, price, price_ts, False, 1, 18, 100_000, expected, "Open"):
            raise Stop("lot read-back does not match the seller, W payout, snapshot or convention")
        expiry = strict_int(lot["expires_at"], "lot expiry")
        if expiry - strict_int(lot["created_at"], "lot creation") != 86_400:
            raise Stop("lot life is not the intended 86400 seconds")
        offers = {}
        for name, who, bps, refining in OFFERS:
            buyer = self.keys[who].public_key
            offers[who] = self.invoke(
                who, kb, "place_offer", name, "--buyer", buyer,
                "--lot_id", "1", "--batch_index", "0", "--payout_bps", str(bps),
                "--refining", str(refining), "--handling", "0", "--assay", "0",
                "--expires_at", str(expiry),
                args=[buyer, 1, 0, bps, refining, 0, 0, expiry])
            offer = self.read("seller", kb, "get_offer", "--offer_id", str(offers[who]))
            if (offer["buyer"], offer["lot_id"], offer["batch_index"], offer["payout_bps"],
                    strict_int(offer["refining"], "refining"),
                    strict_int(offer["handling"], "handling"),
                    strict_int(offer["assay"], "assay"), strict_int(offer["net"], "net"),
                    offer["expires_at"], offer["status"]) != \
                    (buyer, 1, 0, bps, refining, 0, 0, nets[who], expiry, "Live"):
                raise Stop(f"{name} read-back is not the intended bid")
        if self.read("seller", kb, "batch_offers", "--lot_id", "1", "--batch_index", "0") != \
                [offers["refiner_a"], offers["refiner_b"]]:
            raise Stop("batch offer list is not the two committed offers")
        best = self.read("seller", kb, "best_offer", "--lot_id", "1", "--batch_index", "0")
        if best != offers["refiner_b"]:
            raise Stop("the lower headline did not win on net; stopping")
        net = nets["refiner_b"]
        buyer_b = self.keys["refiner_b"].public_key
        self.invoke("admin", dollar, "mint", "mint-testdollar-b",
                    "--to", buyer_b, "--amount", str(net), args=[buyer_b, net])
        self.invoke("seller", kb, "accept_offer", "accept",
                    "--seller", seller, "--offer_id", str(best), args=[seller, best])
        accepted = self.read("seller", kb, "get_offer", "--offer_id", str(best))
        if accepted["status"] != "Accepted" or accepted["expires_at"] != expiry:
            raise Stop("accepted offer or its expiry moved")
        # Dual authorisation: seller is the source; the buyer's entry, with
        # the exact nested TESTDOLLAR transfer to the W, is checked whole
        # before either signature.
        settled = self.invoke(
            "seller", kb, "settle", "settle", "--offer_id", str(best), args=[best],
            auth=[("source", []),
                  ("refiner_b", [{"contract": dollar, "function": "transfer",
                                  "args": [buyer_b, w, net], "nested": []}])])
        if settled != net:
            raise Stop(f"committed settle returned {settled!r}, not the exact net {net}")
        after_settle = self.balances(dollar, where)
        if after_settle != {"refiner_a": 0, "refiner_b": 0, "seller": 0,
                            "payout": net, "karatbid": 0}:
            raise Stop(f"balances after settlement wrong: {after_settle}")
        self.invoke("seller", payout, "withdraw", "withdraw",
                    "--token", dollar, "--to", seller, "--amount", str(net),
                    args=[dollar, seller, net])
        balances = self.balances(dollar, where)
        if balances != {"refiner_a": 0, "refiner_b": 0, "seller": net,
                        "payout": 0, "karatbid": 0}:
            raise Stop(f"final balances wrong: {balances}")
        lot = self.read("seller", kb, "get_lot", "--lot_id", "1")
        offer_b = self.read("seller", kb, "get_offer", "--offer_id", str(best))
        if lot["batches"][0]["status"] != "Sold" or \
                lot["batches"][0]["accepted_offer"] != best or \
                offer_b["status"] != "Settled" or \
                self.read("seller", kb, "best_offer", "--lot_id", "1",
                          "--batch_index", "0") != 0:
            raise Stop("batch is not Sold, offer not Settled, or a winner remains eligible")
        # A duplicate settle must be refused in simulation with the exact
        # contract error, not any failure at all.
        dup = run(invoke_cmd(cfg, seller, kb, "settle", ["--offer_id", str(best)],
                             "--send=no"), expect_ok=False, timeout=60)
        if dup.returncode == 0 or "Error(Contract, #28)" not in (dup.stdout + dup.stderr):
            raise Stop("duplicate settle was not refused as Error(Contract, #28): "
                       f"{(dup.stdout + dup.stderr).strip()[-300:]}")
        # The token's own W event: exactly one, this transaction, exact
        # topics and value. The receiver topic is the underlying payout
        # contract; the W id rides in the value (measured 2026-12-16, when
        # a first form of this check expected the W strkey and stopped a
        # run whose chain state was correct).
        from stellar_sdk.soroban_rpc import EventFilter
        settle_tx = self.record["transactions"]["settle"]
        events = self.server.get_events(
            start_ledger=settle_tx["ledger"], end_ledger=settle_tx["ledger"] + 1,
            filters=[EventFilter(contract_ids=[dollar])]).events or []
        event = select_settle_event(events, settle_tx["hash"])
        topics = [decode_scval(t) for t in event.topic]
        value = decode_scval(event.value)
        if event.contract_id != dollar or event.ledger != settle_tx["ledger"] or \
                topics != ["transfer", buyer_b, payout, f"TESTDOLLAR:{admin}"] or \
                value != {"amount": net, "to_muxed_id": 1}:
            raise Stop(f"W transfer event moved: topics {topics} value {value}")
        # ML-DSA: the contract's message, the signer's message and the named
        # construction must agree before signing; proposal and cancel only.
        nonce = self.read("admin", kb, "upgrade_nonce")
        if nonce != 0 or self.read("admin", kb, "pending_upgrade") is not None:
            raise Stop("upgrade nonce or pending state is not fresh")
        digest = WASMS["karatbid"][2]
        want_message = (b"karatbid:upgrade:v1:" + kb.encode() + b":" +
                        bytes.fromhex(digest) + (0).to_bytes(8, "big")).hex()
        contract_message = self.read("admin", kb, "upgrade_message", "--wasm_hash", digest)
        signer_message = self.signer("message", "--contract", kb, "--wasm-hash", digest,
                                     "--nonce", "0").lower()
        if str(contract_message).lower() != want_message or signer_message != want_message:
            raise Stop("ML-DSA message constructions disagree; not signing")
        signature = self.signer("sign", "--key-file", str(seed), "--contract", kb,
                                "--wasm-hash", digest, "--nonce", "0").lower()
        if not re.fullmatch(r"[0-9a-f]{4840}", signature):
            raise Stop("ML-DSA signature is not 2420 bytes of hex")
        eta = self.invoke("admin", kb, "propose_upgrade", "propose-upgrade-ml-dsa",
                          "--wasm_hash", digest, "--signature", signature,
                          args=[digest, signature])
        pending = self.read("admin", kb, "pending_upgrade")
        close = self.record["transactions"]["propose-upgrade-ml-dsa"]["ledger_close_unix"]
        if self.read("admin", kb, "upgrade_nonce") != 1 or \
                pending != {"eta": eta, "wasm_hash": digest} or \
                (close is not None and eta != close + 86_400):
            raise Stop(f"proposal nonce, hash or one-day ETA moved: {pending} eta {eta}")
        self.invoke("admin", kb, "cancel_upgrade", "cancel-upgrade", args=[])
        if self.read("admin", kb, "pending_upgrade") is not None or \
                self.read("admin", kb, "upgrade_nonce") != 1:
            raise Stop("cancel left a pending upgrade or moved the nonce")
        self.record.update({
            "lot_id": 1, "w_payout": w, "reference": expected, "offers": offers,
            "best_offer": best, "net": net, "nets": nets,
            "balances_before_mint": before, "balances_after_settle": after_settle,
            "balances": balances, "pending_upgrade_seen": pending,
            "upgrade_nonce_after_cancel": 1, "pending_after_cancel": None,
            "to_muxed_id": 1, "settle_event": {"topics": topics, "value": value,
                                                "ledger": event.ledger, "id": event.id},
            "duplicate_settle": "Error(Contract, #28) in live-state simulation; "
                                "a simulation, not an included transaction",
            "lot_read_back": lot, "offer_b_read_back": offer_b})
        self.record["journal_reconciliation"] = reconcile_journal(
            read_journal(self.journal_path), session=self.journal_session,
            transactions={k: v for k, v in self.record["transactions"].items()
                          if not k.startswith("friendbot-")})
        self.save_record()
        hashes = [t["hash"] for t in self.record["transactions"].values()]
        try:
            self.record["ms_audit"] = run(
                [sys.executable, str(ROOT / "scripts/ledger-ms-audit.py"),
                 "--horizon", cfg.horizon, *hashes], timeout=300).stdout
        except Stop as e:
            self.record["status"] = "chain complete; millisecond audit failed"
            self.record["ms_audit_error"] = str(e)
            self.save_record()
            raise
        self.record["status"] = "complete"
        self.record["completed_at_utc"] = datetime.datetime.now(
            datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.save_record()
        self.journal("complete", transactions=len(hashes))
        print(self.record["ms_audit"])
        print(f"journey complete; record in {cfg.private / 'journey.json'}")


def self_test():
    # v1's recorded figures, as arithmetic fixtures only.
    assert reference_value(367_369_500_000, 18, 100_000) == 88_584_027_686
    assert net_of(88_584_027_686, 9500, 5_000_000_000) == 79_154_826_301
    assert net_of(88_584_027_686, 9200, 500_000_000) == 80_997_305_471
    assert parse_cli('"CB2UDVFQ"') == "CB2UDVFQ" and parse_cli("42") == 42
    assert parse_cli('{"net": "5"}') == {"net": "5"} and parse_cli("") is None
    for bad in (True, 1.8, "0367", "5.0", None):
        try:
            strict_int(bad, "x"); raise AssertionError(f"strict_int took {bad!r}")
        except Stop:
            pass
    def source_record(price=367_369_500_000, ts=1_797_499_000, read=1_797_500_000,
                      resolution=43_200):
        return {"oracle_id": ORACLE_ID, "reference_token": REFERENCE_TOKEN, "base": "USD",
                "decimals": 8, "resolution_secs": resolution, "price_raw": price,
                "price_timestamp": ts, "read_at_unix": read,
                "read_at_utc": datetime.datetime.fromtimestamp(
                    read, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "rpc_url": REFERENCE_RPC_URL, "network_passphrase": PUBLIC_PASSPHRASE,
                "raw_cli_output": {
                    "base": '{"Other": "USD"}', "decimals": "8",
                    "resolution": str(resolution),
                    "lastprice": json.dumps({"price": str(price), "timestamp": ts}),
                    "lastprice_returncode": 0}}
    record = source_record()
    assert validate_source_record(record, 1_797_500_000)["price_raw"] == 367_369_500_000
    # Every variation a review reproduced, plus its neighbours: empty raw
    # output, a declared price one unit from the raw bytes, read time 1,
    # stale, contradictory and mistyped fields. One change per case.
    for broken in ({**record, "price_raw": True}, {**record, "price_raw": 1.8},
                   {**record, "price_raw": "367369500000"},
                   {**record, "resolution_secs": True}, {**record, "base": "EUR"},
                   {**record, "oracle_id": REFERENCE_TOKEN},
                   {**record, "raw_cli_output": {}},
                   {**record, "raw_cli_output": {**record["raw_cli_output"], "lastprice": ""}},
                   {**record, "raw_cli_output": {**record["raw_cli_output"],
                                                 "lastprice_returncode": True}},
                   {**record, "raw_cli_output": {**record["raw_cli_output"], "extra": "x"}},
                   {**record, "price_raw": record["price_raw"] + 1},
                   {**record, "price_timestamp": record["price_timestamp"] + 1},
                   {**record, "resolution_secs": 43_201},
                   {**record, "read_at_unix": 1, "read_at_utc": "1970-01-01T00:00:01Z"},
                   {**record, "read_at_utc": "2001-01-01T00:00:00Z"},
                   source_record(ts=1_797_500_301),              # ahead of the read
                   source_record(ts=1_797_500_000 - 43_201),     # stale at the read
                   source_record(ts=1_797_500_000 - 43_200 + 899),  # no setup room
                   source_record(read=1_797_500_301, ts=1_797_500_000)):  # read ahead of ledger
        try:
            validate_source_record(broken, 1_797_500_000)
            raise AssertionError(f"source record accepted {broken}")
        except Stop:
            pass
    # Fee and operation bounds, strict types included.
    assert check_fee_operation_bounds(FEE_BOUND_STROOPS, 1, "x") == FEE_BOUND_STROOPS
    for fee, count in ((0, 1), (-1, 1), (FEE_BOUND_STROOPS + 1, 1), (100, 0),
                       (100, 2), (True, 1), (100.0, 1), (100, True)):
        try:
            check_fee_operation_bounds(fee, count, "x")
            raise AssertionError(f"fee/operation bound took {(fee, count)}")
        except Stop:
            pass
    # Journal reconciliation: interruption and unknown outcomes simulated
    # locally, no chain anywhere near it.
    h1, h2 = "a" * 64, "b" * 64
    intent = {"event": "tx_intent", "session": "s1", "label": "settle", "expected_hash": h1}
    outcome = {"event": "tx_outcome", "session": "s1", "label": "settle",
               "hash": h1, "status": "SUCCESS", "ledger": 7}
    assert reconcile_journal([intent, outcome], session="s1",
                             transactions={"settle": {"hash": h1}})["successful"] == 1
    assert reconcile_journal([intent, {"event": "tx_send_uncertain", "label": "settle",
                                       "expected_hash": h1}, outcome])["terminal"] == 1
    assert reconcile_journal([intent, {"event": "tx_refused", "label": "settle",
                                       "expected_hash": h1}])["successful"] == 0
    for broken_journal in (
            [intent],                                        # interrupted after intent
            [intent, {"event": "tx_send_uncertain", "label": "settle",
                      "expected_hash": h1}],                 # unknown outcome
            [outcome],                                       # outcome, no intent
            [intent, intent],                                # repeated hash
            [intent, outcome, outcome],                      # two endings
            [intent, {**outcome, "label": "withdraw"}],
            [intent, {**outcome, "status": "NOT_FOUND"}],
            [{**intent, "expected_hash": "short"}]):
        try:
            reconcile_journal(broken_journal)
            raise AssertionError(f"journal accepted {broken_journal}")
        except Stop:
            pass
    try:  # a recorded transaction the journal never saw succeed
        reconcile_journal([intent, outcome], session="s1",
                          transactions={"settle": {"hash": h1}, "extra": {"hash": h2}})
        raise AssertionError("unreconciled recorded transaction accepted")
    except Stop:
        pass
    # Missing event history is its own named gap, never a mismatch.
    import types
    ev = types.SimpleNamespace(transaction_hash=h1)
    assert select_settle_event([ev], h1) is ev
    for events, word in (([], "missing"), ([types.SimpleNamespace(transaction_hash=h2)], "missing"),
                         ([ev, ev], "contradictory")):
        try:
            select_settle_event(events, h1)
            raise AssertionError("event history gap accepted")
        except Stop as e:
            assert word in str(e), e
    assert intended_nets(367_369_500_000)[1]["refiner_b"] == 80_997_305_471
    for price in (622_069_536_000, 900_000_000_000):   # tie region and flipped
        try:
            nets = intended_nets(price)[1]
            assert nets["refiner_b"] > nets["refiner_a"], nets
            raise AssertionError(f"ordering gate let {price} through: {nets}")
        except Stop:
            pass
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        occupied = Path(tmp) / "occupied"; occupied.mkdir()
        (occupied / "unrelated").write_text("x"); os.chmod(occupied, 0o755)
        try:
            validate_new_private_dir(occupied); raise AssertionError("occupied dir taken")
        except Stop:
            assert (occupied.stat().st_mode & 0o777) == 0o755, "permissions were touched"
        assert validate_new_private_dir(Path(tmp) / "new").name == "new"
        private = Path(tmp) / "journey.json"; write_private(private, "{}\n")
        assert (private.stat().st_mode & 0o777) == 0o600
    try:
        check_private_dir(ROOT / "keys")
        raise AssertionError("private dir inside the repo accepted")
    except Stop:
        pass

    class Cfg:
        stellar, rpc_url, network_passphrase = "stellar", RPC_URL, TESTNET_PASSPHRASE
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
        from importlib.metadata import version as _pkg_version
        assert _pkg_version("stellar-sdk") == SDK_VERSION, _pkg_version("stellar-sdk")
        from stellar_sdk import scval
        value = scval.to_map({scval.to_symbol("to_muxed_id"): scval.to_uint64(7),
                              scval.to_symbol("amount"): scval.to_int128(5)})
        assert extract_muxed_id(value) == 7 and extract_muxed_id(value.to_xdr()) == 7
        assert decode_scval(value) == {"amount": 5, "to_muxed_id": 7}
        sdk = "stellar-sdk event and argument shapes checked"
    except ImportError:
        if os.environ.get("KARATBID_REQUIRE_SDK") == "1":
            raise Stop("KARATBID_REQUIRE_SDK=1 and stellar-sdk is not installed; "
                       "the SDK branches are mandatory in this run, not skippable")
        sdk = "stellar-sdk not installed; event shape not checked here"
    req = friendbot_request(FRIENDBOT_URL, "G" + "A" * 55)
    assert req.get_header("User-agent") == "KaratBid-journey/1.0"
    assert len(STEPS) == 10
    print(f"self-test ok: arithmetic, strict integers, raw source re-parse and "
          f"chronology, fee/operation bounds, journal interruption and unknown "
          f"outcome, missing event history, ordering gate, private dir, CLI "
          f"shapes, unknown-outcome stop; {sdk}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--private-dir", help="new directory outside the repo for keys")
    ap.add_argument("--execute", action="store_true", help="really run it on testnet")
    ap.add_argument("--dry-run", action="store_true",
                    help="actual read-only preflight, then the plan; nothing signed")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--source-record",
                    help="dated JSON record from scripts/live-reference.sh")
    ap.add_argument("--price-raw", type=int, help="optional cross-check of the record")
    ap.add_argument("--price-timestamp", type=int, help="optional cross-check")
    ap.add_argument("--reference-token", help="optional cross-check")
    ap.add_argument("--rpc-url", default=RPC_URL)
    ap.add_argument("--horizon", default=HORIZON_URL)
    ap.add_argument("--friendbot", default=FRIENDBOT_URL)
    ap.add_argument("--network-passphrase", default=TESTNET_PASSPHRASE)
    ap.add_argument("--stellar", default="stellar")
    cfg = ap.parse_args()
    if cfg.self_test:
        return self_test()
    if not cfg.private_dir:
        ap.error("--private-dir is required")
    cfg.private = check_private_dir(cfg.private_dir)
    source = None
    if cfg.source_record:
        def no_dupes(pairs):
            out = {}
            for k, v in pairs:
                if k in out:
                    raise Stop(f"duplicate JSON key {k!r} in the source record")
                out[k] = v
            return out
        source = json.loads(Path(cfg.source_record).read_text(), object_pairs_hook=no_dupes)
        for flag, key in ((cfg.price_raw, "price_raw"),
                          (cfg.price_timestamp, "price_timestamp"),
                          (cfg.reference_token, "reference_token")):
            if flag is not None and flag != source.get(key):
                raise Stop(f"--{key.replace('_', '-')} disagrees with the source record")
    items, facts = preflight(cfg, source)
    print("Preflight (actual, read-only; no keys, no Friendbot, nothing signed):")
    for name, ok, detail in items:
        print(f"  {'ok  ' if ok else 'FAIL'} {name}: {detail}")
    if cfg.dry_run or not cfg.execute:
        print("\nPlan, separately. With --execute this run would:")
        for i, step in enumerate(STEPS, 1):
            print(f"  {i}. {step}")
        print(f"Keys, journal.jsonl and journey.json would live in {cfg.private} "
              "(0700/0600, never printed).")
        if not all(ok for _, ok, _ in items):
            print("Preflight has failures above; --execute would refuse.")
            sys.exit(1)
        return
    failed = [name for name, ok, _ in items if not ok]
    if failed:
        raise Stop(f"preflight failed ({', '.join(failed)}); no key was generated "
                   "and Friendbot was not called")
    journey = Journey(cfg)
    try:
        journey.run_journey(facts)
    except BaseException as e:
        journey.journal("stopped", error=type(e).__name__, detail=str(e)[:500])
        if journey.record_path is not None and journey.record["status"] == "incomplete":
            journey.record["stopped"] = f"{type(e).__name__}: {e}"
            journey.save_record()
        raise


if __name__ == "__main__":
    try:
        main()
    except Stop as e:
        print(f"stopped: {e}", file=sys.stderr)
        sys.exit(1)
