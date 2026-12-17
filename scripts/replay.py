#!/usr/bin/env python3
"""One keyless judge path: replay a named KaratBid run from its own raw
manifest, then optionally read current testnet state for a known lot.

  python3 scripts/replay.py                          # run 1 (default), offline
  python3 scripts/replay.py --run client             # run 2, raw manifest
  python3 scripts/replay.py --run client-safety      # run 3, raw manifest
  python3 scripts/replay.py --run original --live --lot 1
  python3 scripts/replay.py --self-test              # offline checks

Each run is driven by its own manifest and nothing is selected by amount:
contracts, accounts, price snapshot, lot, offers, accepted offer, W payout,
settlement and withdrawal transactions, transfer event, effects, ledgers and
balances must all agree inside that one manifest, and a run summary, where
one exists, must match its manifest's pinned digest and the same receipt.
A same-amount record from another run is therefore refused, not merged.
Failures name their class: "missing:" for an absent field or record,
"mismatch:" for a present record that disagrees. Eligibility is judged at
ledger time where a ledger time is available; the machine clock is never
substituted for it.

No keys, nothing signed, no wallet. Captured history, recalculation and
current state are kept apart and labelled; a failed current read never
rewrites history. v1 has no events of its own, no counters and no lot
enumeration, so live reads take a known lot id and then walk every batch
and offer of that lot. A losing offer still stored as Live does not make
an open batch. The separate offline verifier is scripts/verify-journey.py;
this replay binds and presents one receipt, it does not re-verify envelopes.
Truth labels: $0 Stellar testnet, fresh controlled accounts, a labelled
mock, valueless TESTDOLLAR, synthetic offers; no users, pilot, escrow,
custody by KaratBid, assay or commercial compliance are claimed.
"""
import argparse, hashlib, json, re, shutil, subprocess, urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RECORDS = ROOT / "evidence/2026-12-16"
# "run" is the manifest's own run field; run 1's manifest predates that field,
# so None means the field must be absent rather than naming another run.
RUNS = {
    "original": {"manifest": RECORDS / "manifest.json", "run": None,
                 "label": "run 1, original", "summary": None},
    "client": {"manifest": RECORDS / "client-manifest.json", "run": "client",
               "label": "run 2, controlled client repeat",
               "summary": RECORDS / "client-journey.json"},
    "client-safety": {"manifest": RECORDS / "client-safety-manifest.json",
                      "run": "client-safety",
                      "label": "run 3, controlled safety-client repeat",
                      "summary": RECORDS / "client-safety-journey.json"},
}
PASSPHRASE = "Test SDF Network ; September 2015"
RPC = "https://soroban-testnet.stellar.org"
HORIZON = "https://horizon-testnet.stellar.org"


class ReplayCheck(Exception):
    """A receipt that is missing a record, or whose records disagree."""


def missing(what):
    raise ReplayCheck(f"missing: {what}")


def mismatch(what):
    raise ReplayCheck(f"mismatch: {what}")


def expect(cond, what):
    if not cond:
        mismatch(what)


def need(obj, key, where):
    if not isinstance(obj, dict):
        mismatch(f"{where} is not an object")
    if key not in obj:
        missing(f"{where}.{key}")
    return obj[key]


def integer(value, where):
    """Strict integer: a JSON boolean or float is a mismatch, never a number.
    Contract reads carry some integers as decimal strings; those are exact."""
    if isinstance(value, bool):
        mismatch(f"{where} is a boolean, not an integer")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and re.fullmatch(r"-?\d+", value):
        return int(value)
    mismatch(f"{where} is not an integer: {value!r}")


def amount_units(text, where):
    m = re.fullmatch(r"(\d+)(?:\.(\d{1,7}))?", str(text))
    if not m:
        mismatch(f"{where} is not a 7-decimal amount: {text!r}")
    return int(m.group(1)) * 10_000_000 + int((m.group(2) or "").ljust(7, "0") or 0)


def loads_strict(text, where):
    def no_duplicates(pairs):
        obj = {}
        for k, v in pairs:
            if k in obj:
                mismatch(f"{where} repeats the key {k!r}")
            obj[k] = v
        return obj
    return json.loads(text, object_pairs_hook=no_duplicates)


def money(units):
    units = int(units)
    return f"{'-' if units < 0 else ''}{abs(units) // 10_000_000:,}.{abs(units) % 10_000_000:07d}"


def when(ts):
    return datetime.fromtimestamp(int(ts), timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def parse_utc(text, where):
    try:
        return int(datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ")
                   .replace(tzinfo=timezone.utc).timestamp())
    except (TypeError, ValueError):
        mismatch(f"{where} is not a UTC timestamp: {text!r}")


def reference(price_raw, karat, gross_mg):  # contract arithmetic, floored
    return int(price_raw) * int(gross_mg) * int(karat) * 10_000 // (24 * 311_034_768 * 10)


def quoted_net(ref, o):
    return (ref * integer(o["payout_bps"], "offer.payout_bps") // 10_000
            - integer(o["refining"], "offer.refining")
            - integer(o["handling"], "offer.handling")
            - integer(o["assay"], "offer.assay"))


def eligibility(lot, batch, offer, ledger_time):
    """Why an offer can or cannot rank; mirrors best_offer in v1. Time-bound
    reasons need ledger time: with none available they stay unestablished
    rather than borrowing the machine clock."""
    if lot.get("cancelled"):
        return "ineligible: lot cancelled"
    if batch.get("status") != "Open":
        return f"ineligible: batch is {batch.get('status')}, not Open"
    if offer.get("status") != "Live":
        return f"ineligible: stored status {offer.get('status')}"
    if ledger_time is None:
        return ("eligibility not established: no ledger time available, "
                "and the machine clock is not ledger time")
    if ledger_time >= int(lot["expires_at"]):
        return "ineligible: lot expired at ledger time"
    if ledger_time >= int(offer["expires_at"]):
        return "ineligible: offer expired at ledger time"
    return "eligible: Live, unexpired at ledger time, on an Open batch"


def effect_of(effects, label, kind):
    rows = need(effects, label, "effects")
    found = [e for e in rows if isinstance(e, dict) and e.get("type") == kind]
    if not found:
        missing(f"effects.{label} {kind}")
    if len(found) > 1:
        mismatch(f"effects.{label} carries {len(found)} {kind} records")
    return found[0]


def check_effect(e, where, net, issuer, **fields):
    expect(amount_units(need(e, "amount", where), where + ".amount") == net,
           f"{where} amount is not the accepted net")
    expect(need(e, "asset_code", where) == "TESTDOLLAR", f"{where} asset")
    expect(need(e, "asset_issuer", where) == issuer, f"{where} asset issuer")
    for k, v in fields.items():
        expect(need(e, k, where) == v, f"{where}.{k} does not belong to this run")


def validate(name, m, summary=None):
    """Bind one manifest to itself, field by field, and return its receipt.
    Identity does the work, never the amount: runs 1 and 2 share every
    amount, so amount-only matching could not tell their records apart."""
    cfg_run = RUNS[name]
    expect(need(m, "network_passphrase", "manifest") == PASSPHRASE, "network passphrase")
    if cfg_run["run"] is None:
        expect("run" not in m, "run 1 manifest names another run")
    else:
        expect(need(m, "run", "manifest") == cfg_run["run"],
               f"manifest run field is not {cfg_run['run']!r}")
    contracts, accounts = need(m, "contracts", "manifest"), need(m, "accounts", "manifest")
    reads = need(m, "reads", "manifest")
    config, lot = need(reads, "config", "reads"), need(reads, "get_lot_1", "reads")
    expect(need(config, "admin", "reads.config") == need(accounts, "admin", "accounts"),
           "config admin")
    expect(need(config, "oracle", "reads.config") == need(contracts, "labelled_mock", "contracts"),
           "config oracle is not this run's labelled mock")
    expect(need(config, "settlement_token", "reads.config")
           == need(contracts, "testdollar", "contracts"), "config settlement token")
    seller = need(accounts, "seller", "accounts")
    expect(need(lot, "seller", "lot") == seller, "lot seller")
    expect(need(lot, "payout", "lot") == need(contracts, "payout_account", "contracts"),
           "lot payout is not this run's payout contract")
    expect(need(reads, "payout_owner", "reads") == seller, "payout owner")
    w_payout = need(lot, "payout_strkey", "lot")
    payout_id = integer(need(lot, "payout_id", "lot"), "lot.payout_id")
    if "w_payout" in m:
        expect(m["w_payout"] == w_payout, "manifest W payout is not the lot's W payout")
    price = need(m, "dated_price", "manifest")
    expect(integer(need(price, "price_raw_8dp_usd_per_xaum_token", "dated_price"),
                   "dated_price.price") == integer(need(lot, "snapshot_price_raw", "lot"),
                                                    "lot.snapshot_price_raw"),
           "dated price is not the lot snapshot price")
    expect(integer(need(price, "timestamp", "dated_price"), "dated_price.timestamp")
           == integer(need(lot, "snapshot_timestamp", "lot"), "lot.snapshot_timestamp"),
           "dated price time is not the lot snapshot time")
    batches = need(lot, "batches", "lot")
    if not batches:
        missing("lot.batches entries")
    offers, refs = {}, []
    for i, batch in enumerate(batches):
        ref = reference(integer(lot["snapshot_price_raw"], "lot.snapshot_price_raw"),
                        integer(need(batch, "karat", "batch"), "batch.karat"),
                        integer(need(batch, "gross_mg", "batch"), "batch.gross_mg"))
        expect(ref == integer(need(batch, "reference", "batch"), "batch.reference"),
               f"batch {i} reference does not recompute from this run's snapshot")
        refs.append(ref)
        for oid in need(reads, f"batch_offers_1_{i}", "reads"):
            o = need(reads, f"get_offer_{oid}", "reads")
            expect(integer(need(o, "lot_id", "offer"), "offer.lot_id") == 1
                   and integer(need(o, "batch_index", "offer"), "offer.batch_index") == i,
                   f"offer {oid} does not belong to lot 1 batch {i}")
            expect(need(o, "buyer", "offer") in (accounts.get("refiner_a"),
                                                 accounts.get("refiner_b")),
                   f"offer {oid} buyer is not an account of this run")
            expect(quoted_net(ref, o) == integer(need(o, "net", "offer"), "offer.net"),
                   f"offer {oid} net does not recompute")
            offers[oid] = o
    batch = batches[0]
    accepted = integer(need(batch, "accepted_offer", "batch"), "batch.accepted_offer")
    if accepted not in offers:
        missing(f"accepted offer {accepted} among this run's offers")
    chosen = offers[accepted]
    net = integer(chosen["net"], "offer.net")
    expect(need(batch, "status", "batch") == "Sold", "batch is not Sold")
    expect(need(chosen, "status", "offer") == "Settled", "accepted offer is not Settled")

    rows = need(m, "transactions", "manifest")
    labels = [need(t, "label", "transaction") for t in rows]
    hashes = [need(t, "hash", "transaction") for t in rows]
    expect(len(set(labels)) == len(labels), "transaction labels repeat")
    expect(len(set(hashes)) == len(hashes), "transaction hashes repeat")
    tx = dict(zip(labels, rows))
    for label in ("settle", "withdraw"):
        if label not in tx:
            missing(f"transactions.{label}")
        expect(need(tx[label], "source_account", label) == seller,
               f"{label} source is not this run's seller")
        header = need(need(m, "ledger_headers", "manifest"),
                      str(integer(need(tx[label], "ledger", label), f"{label}.ledger")),
                      "ledger_headers")
        expect(need(header, "closed_at", "ledger header") == need(tx[label], "created_at", label),
               f"{label} time is not its ledger close time")
    settle_time = parse_utc(tx["settle"]["created_at"], "settle ledger close")

    events = need(m, "settle_events", "manifest")
    if not events:
        missing("settle_events entries")
    expect(len(events) == 1, "more than one settlement event")
    ev = events[0]
    expect(need(ev, "txHash", "settle event") == tx["settle"]["hash"],
           "transfer event belongs to another transaction")
    expect(integer(need(ev, "ledger", "settle event"), "event.ledger")
           == integer(tx["settle"]["ledger"], "settle.ledger"), "transfer event ledger")
    expect(need(ev, "contractId", "settle event") == contracts["testdollar"],
           "transfer event token is not this run's TESTDOLLAR")

    effects, issuer = need(m, "effects", "manifest"), accounts["admin"]
    check_effect(effect_of(effects, "settle", "account_debited"), "effects.settle debit",
                 net, issuer, account=chosen["buyer"])
    check_effect(effect_of(effects, "settle", "contract_credited"), "effects.settle credit",
                 net, issuer, contract=contracts["payout_account"],
                 contract_muxed=w_payout, contract_muxed_id=str(payout_id))
    check_effect(effect_of(effects, "withdraw", "contract_debited"), "effects.withdraw debit",
                 net, issuer, contract=contracts["payout_account"])
    check_effect(effect_of(effects, "withdraw", "account_credited"), "effects.withdraw credit",
                 net, issuer, account=seller)
    balances = need(m, "balances_at_collection", "manifest")
    expect(integer(need(balances, "seller", "balances"), "balances.seller") == net
           and integer(need(balances, "payout", "balances"), "balances.payout") == 0
           and integer(need(balances, "karatbid", "balances"), "balances.karatbid") == 0,
           "collection balances do not match this receipt")

    if summary is not None:
        # The older summary is a claim about this receipt, never a second
        # source of truth: every field it names must be this run's.
        for k, v in need(summary, "contracts", "summary").items():
            if k in contracts:
                expect(v == contracts[k], f"summary contract {k} is another run's")
        expect(need(summary, "accounts", "summary") == accounts, "summary accounts")
        expect(need(summary, "w_payout", "summary") == w_payout, "summary W payout")
        expect(integer(need(summary, "to_muxed_id", "summary"), "summary.to_muxed_id")
               == payout_id, "summary W ID")
        expect(integer(need(summary, "reference", "summary"), "summary.reference") == refs[0],
               "summary reference")
        expect(integer(need(summary, "net", "summary"), "summary.net") == net, "summary net")
        expect(integer(need(summary, "best_offer", "summary"), "summary.best_offer") == accepted,
               "summary best offer")
        for label in ("settle", "withdraw"):
            s = need(need(summary, "transactions", "summary"), label, "summary.transactions")
            expect(need(s, "hash", "summary transaction") == tx[label]["hash"]
                   and integer(need(s, "ledger", "summary transaction"), "summary ledger")
                   == integer(tx[label]["ledger"], f"{label}.ledger"),
                   f"summary {label} is another run's transaction")
    return {"lot": lot, "batches": batches, "refs": refs, "offers": offers,
            "accepted": accepted, "net": net, "tx": tx, "event": ev,
            "settle_time": settle_time, "w_payout": w_payout, "payout_id": payout_id}


def load_run(name):
    cfg = RUNS[name]
    if not cfg["manifest"].exists():
        missing(str(cfg["manifest"].relative_to(ROOT)))
    m = loads_strict(cfg["manifest"].read_text(), cfg["manifest"].name)
    summary = None
    if cfg["summary"] is not None:
        pinned = need(m, "source_summary", "manifest")
        expect(need(pinned, "file", "source_summary")
               == str(cfg["summary"].relative_to(ROOT)), "manifest pins another summary file")
        if not cfg["summary"].exists():
            missing(str(cfg["summary"].relative_to(ROOT)))
        raw = cfg["summary"].read_bytes()
        expect(hashlib.sha256(raw).hexdigest() == need(pinned, "sha256", "source_summary"),
               "summary bytes are not the digest this manifest pins")
        summary = loads_strict(raw.decode(), cfg["summary"].name)
    return m, summary


def replay(name, m, summary=None):
    r = validate(name, m, summary)
    lot, contracts = r["lot"], m["contracts"]
    print(f"\nCaptured replay, {RUNS[name]['label']} (collected {m['collected_at_utc']}, "
          f"manifest {RUNS[name]['manifest'].relative_to(ROOT)}):")
    print(f"  {m['what']}")
    print("  Controlled testnet, labelled mock, TESTDOLLAR has no value, synthetic "
          "offers, one settled batch. The mock cannot authenticate its seed. "
          "This receipt is immutable record, separate from any editable example.")
    for k in ("karatbid", "labelled_mock", "payout_account", "testdollar"):
        print(f"  {k}: {contracts[k]}")
    print(f"  Mock snapshot {lot['snapshot_price_raw']} raw (8dp USD per XAUM token, "
          f"never spot melt) at {when(lot['snapshot_timestamp'])}; lot 1 created "
          f"{when(lot['created_at'])}, price age "
          f"{lot['created_at'] - lot['snapshot_timestamp']}s of 43200, expiring "
          f"{when(lot['expires_at'])} (one day here; v1 maximum 14 days).")
    for i, batch in enumerate(r["batches"]):
        print(f"  Batch {i}: {batch['karat']}k, {batch['gross_mg']:,} mg, status "
              f"{batch['status']}, accepted offer {batch['accepted_offer']}. "
              f"Reference {money(r['refs'][i])} TESTDOLLAR ({r['refs'][i]} units), recomputed.")
        for oid in m["reads"][f"batch_offers_1_{i}"]:
            o = r["offers"][oid]
            print(f"    Offer {oid}: {o['payout_bps']} bps less refining "
                  f"{money(o['refining'])}, handling {money(o['handling'])}, assay "
                  f"{money(o['assay'])} = quoted net {money(o['net'])} TESTDOLLAR "
                  f"({o['net']} units), buyer {o['buyer']}, expires {when(o['expires_at'])}, "
                  f"stored status {o['status']}; at the settlement ledger time "
                  f"{when(r['settle_time'])}: "
                  f"{eligibility(lot, batch, o, r['settle_time'])}.")
    a, b, ref = r["offers"][1], r["offers"][2], r["refs"][0]
    print(f"  Decision: A's three extra percentage points add "
          f"{money(ref * 9500 // 10000 - ref * 9200 // 10000)} after flooring, but its "
          f"deductions are {money(int(a['refining']) - int(b['refining']))} higher, so "
          f"B leads by {money(int(b['net']) - int(a['net']))} TESTDOLLAR. A controlled "
          f"quote comparison, never a customer saving. Ranking is advisory; the "
          f"seller chose offer {r['accepted']}. Best offer after the sale: "
          f"{m['reads']['best_offer_after_sale']} (none).")
    tx, ev = r["tx"], r["event"]
    print(f"  Receipt: batch Sold, offer {r['accepted']} Settled, settle "
          f"{tx['settle']['hash']} ledger {tx['settle']['ledger']}; transfer event "
          f"{ev['id']} in ledger {ev['ledger']} to the seller's W payout "
          f"{r['w_payout']} (W ID {r['payout_id']}, attribution only: pooled, neither "
          f"unique nor a sub-balance), amount {r['net']} units. Owner withdrawal "
          f"{tx['withdraw']['hash']} ledger {tx['withdraw']['ledger']}.")
    if summary is not None:
        print(f"  The run summary ({RUNS[name]['summary'].relative_to(ROOT)}) matches "
              f"this manifest's pinned digest and this same receipt; summary-only "
              f"fields stay summary-only: {m.get('summary_only')}.")
    print(f"  Balances at collection: {m['balances_at_collection']}. Upgrade proposed "
          f"and cancelled, never carried out on chain (nonce "
          f"{m['reads']['upgrade_nonce']}, pending {m['reads']['pending_upgrade']}).")
    ttl = m["storage_lifetimes_at_collection"]
    print(f"  Storage lifetimes at ledger {ttl['latest_ledger']}: " + ", ".join(
        f"{k} until {v['live_until_ledger']}" for k, v in ttl["entries"].items()
        if isinstance(v, dict)) + ". Current availability is a separate read below.")
    return contracts["karatbid"], m["accounts"]["admin"]


def cli_read(contract, source, fn, *args, cli=None, timeout=30):
    """One unsigned simulation; every failure shape is named, never raised."""
    cli = cli if cli is not None else shutil.which("stellar")
    if not cli:
        return {"unavailable": "stellar CLI not found on PATH; captured history above stands"}
    cmd = [cli, "contract", "invoke", "--id", contract, "--rpc-url", RPC,
           "--network-passphrase", PASSPHRASE, "--source-account", source,
           "--send=no", "--", fn, *args]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"unavailable": f"timeout after {timeout}s"}
    except OSError as e:
        return {"unavailable": f"could not start the CLI: {e}"}
    if r.returncode != 0:
        err = (r.stderr or r.stdout).strip()[-300:]
        kind = "archived/unavailable" if any(
            w in err.lower() for w in ("archiv", "restore", "expired")) else "unavailable"
        return {kind: err or f"exit {r.returncode}"}
    try:
        return json.loads(r.stdout.strip()) if r.stdout.strip() else None
    except json.JSONDecodeError:
        return {"unavailable": "CLI output was not JSON: " + r.stdout.strip()[-200:]}


def ledger_time_of(horizon_page):
    """(sequence, close time) from a Horizon ledgers page, or None. A page
    without a usable record is missing history, not a mismatched one."""
    try:
        record = horizon_page["_embedded"]["records"][0]
        return int(record["sequence"]), parse_utc(record["closed_at"], "ledger close")
    except (KeyError, IndexError, TypeError, ValueError, ReplayCheck):
        return None


def live_ledger_time(timeout=15):
    try:
        with urllib.request.urlopen(
                f"{HORIZON}/ledgers?order=desc&limit=1", timeout=timeout) as page:
            return ledger_time_of(json.load(page))
    except Exception:
        return None


def live(contract, source, lot_id):
    print(f"\nCurrent testnet reads for known lot {lot_id}; simulations, no keys. "
          f"v1 has no lot enumeration:")
    lot = cli_read(contract, source, "get_lot", "--lot_id", str(lot_id))
    if lot is None:
        print(f"  missing: get_lot {lot_id} returned no record (absent or aged-out "
              f"state, not a mismatched record).\n  History above is unchanged.")
        return
    if not isinstance(lot, dict) or "batches" not in lot:
        kind = "missing" if isinstance(lot, dict) and any(
            k in lot for k in ("unavailable", "archived/unavailable")) else "mismatch"
        print(f"  {kind}: get_lot: {lot}\n  Current state not established; "
              f"history above is unchanged.")
        return
    if not isinstance(lot["batches"], list):
        print("  mismatch: get_lot batches is not a list; current state not trusted.")
        return
    ledger_read = live_ledger_time()
    ledger_time = ledger_read[1] if ledger_read else None
    print(f"  Ledger time: {f'ledger {ledger_read[0]} closed {when(ledger_read[1])}' if ledger_read else 'unavailable; time-bound eligibility stays unestablished, the machine clock is not used'}.")
    print(f"  Lot: created {when(lot['created_at'])}, expires {when(lot['expires_at'])}, "
          f"cancelled {lot['cancelled']}, W payout {lot.get('payout_strkey')} "
          f"(ID {lot.get('payout_id')}).")
    for i, batch in enumerate(lot["batches"]):
        ids = cli_read(contract, source, "batch_offers", "--lot_id", str(lot_id),
                       "--batch_index", str(i))
        best = cli_read(contract, source, "best_offer", "--lot_id", str(lot_id),
                        "--batch_index", str(i))
        print(f"  Batch {i}: {batch}, offer ids {ids}, best_offer now {best}.")
        for oid in ids if isinstance(ids, list) else []:
            o = cli_read(contract, source, "get_offer", "--offer_id", str(oid))
            if o is None:
                print(f"    Offer {oid}: missing (no record returned).")
                continue
            reason = (eligibility(lot, batch, o, ledger_time)
                      if isinstance(o, dict) and "status" in o
                      else "state not established")
            print(f"    Offer {oid}: {o}; {reason}.")
    for fn in ("live_reference", "pending_upgrade"):
        print(f"  {fn}: {cli_read(contract, source, fn)}")


def self_test():
    import copy, os, tempfile
    def check(cond, message):
        if not cond:
            raise SystemExit(f"replay self-test failed: {message}")
    check(money(80_997_305_471) == "8,099.7305471", "money")
    check(reference(367_369_500_000, 18, 100_000) == 88_584_027_686, "reference")
    check(reference(370_129_300_000, 18, 100_000) == 89_249_499_914, "run 3 reference")
    lot = {"cancelled": False, "expires_at": 200}
    live_o = {"status": "Live", "expires_at": 200}
    check(eligibility(lot, {"status": "Open"}, live_o, 100).startswith("eligible"), "eligible")
    check("batch is Sold" in eligibility(lot, {"status": "Sold"}, live_o, 100), "sold batch")
    check("offer expired" in eligibility(lot, {"status": "Open"},
          {"status": "Live", "expires_at": 50}, 100), "expired offer")
    check("not established" in eligibility(lot, {"status": "Open"}, live_o, None),
          "no ledger time means no machine-clock eligibility")
    check("batch is Sold" in eligibility(lot, {"status": "Sold"}, live_o, None),
          "a state reason needs no clock")
    check(ledger_time_of({"_embedded": {"records": [
        {"sequence": 7, "closed_at": "2026-12-16T21:05:09Z"}]}})[0] == 7, "ledger time")
    check(ledger_time_of({"_embedded": {"records": []}}) is None, "missing ledger page")
    check("not found" in cli_read("C", "G", "get_lot", cli="")["unavailable"], "missing CLI")
    with tempfile.TemporaryDirectory() as d:  # a CLI that hangs, and one that fails
        for name, body in (("hang", "sleep 5"), ("fail", "echo archived entry >&2; exit 3")):
            f = Path(d) / name; f.write_text(f"#!/bin/sh\n{body}\n"); os.chmod(f, 0o755)
        check("timeout" in cli_read("C", "G", "get_lot", cli=str(Path(d)/"hang"),
              timeout=1)["unavailable"], "timeout shape")
        check("archived/unavailable" in cli_read("C", "G", "get_lot",
              cli=str(Path(d)/"fail")), "archived shape")

    loaded = {name: load_run(name) for name in RUNS}
    receipts = {name: validate(name, m, s) for name, (m, s) in loaded.items()}
    check(receipts["original"]["net"] == receipts["client"]["net"] == 80_997_305_471
          and receipts["client-safety"]["net"] == 81_609_539_920, "three bound nets")
    check(len({r["tx"]["settle"]["hash"] for r in receipts.values()}) == 3, "three settles")

    def refused(name, mutate, kind, what, summary="keep"):
        m, s = copy.deepcopy(loaded[name][0]), copy.deepcopy(loaded[name][1])
        mutate(m)
        try:
            validate(name, m, s if summary == "keep" else summary)
        except ReplayCheck as e:
            check(str(e).startswith(kind + ":"), f"{what}: wanted {kind}, got {e}")
            return
        raise SystemExit(f"replay self-test failed: accepted {what}")

    other = lambda name: copy.deepcopy(loaded[name][0])
    def swap_tx(label, row):
        return lambda m: m["transactions"].__setitem__(
            [t["label"] for t in m["transactions"]].index(label), row)
    tx_of = lambda name, label: [t for t in other(name)["transactions"]
                                 if t["label"] == label][0]
    # Cross-run substitution, including same-amount records (runs 1 and 2
    # share every amount, so only identity can refuse these).
    refused("original", lambda m: m["reads"].__setitem__(
        "get_lot_1", other("client-safety")["reads"]["get_lot_1"]), "mismatch", "run 3 lot in run 1")
    refused("client", lambda m: m.__setitem__(
        "settle_events", other("original")["settle_events"]), "mismatch",
        "same-amount run 1 event in run 2")
    refused("client", lambda m: m["effects"].__setitem__(
        "settle", other("original")["effects"]["settle"]), "mismatch",
        "same-amount run 1 settle effects in run 2")
    refused("client", lambda m: m["reads"].__setitem__(
        "get_offer_2", other("original")["reads"]["get_offer_2"]), "mismatch",
        "same-net run 1 offer in run 2")
    refused("client-safety", swap_tx("settle", tx_of("original", "settle")),
            "mismatch", "run 1 settlement in run 3")
    refused("original", swap_tx("withdraw", tx_of("client", "withdraw")),
            "mismatch", "run 2 withdrawal in run 1")
    refused("client-safety", lambda m: m.__setitem__(
        "dated_price", other("original")["dated_price"]), "mismatch", "run 1 price in run 3")
    refused("client-safety", lambda m: m.__setitem__(
        "w_payout", other("client")["w_payout"]), "mismatch", "run 2 W payout in run 3")
    refused("client", lambda m: None, "mismatch", "run 3 summary bound to run 2",
            summary=copy.deepcopy(loaded["client-safety"][1]))
    refused("client", lambda m: m.__setitem__("run", "client-safety"),
            "mismatch", "relabeled run field")
    # Missing is its own class, never dressed as a mismatch, and the reverse.
    refused("client-safety", lambda m: m.pop("effects"), "missing", "absent effects")
    refused("original", lambda m: m.__setitem__("settle_events", []),
            "missing", "absent transfer event")
    refused("client", lambda m: m["ledger_headers"].pop(
        str(tx_of("client", "settle")["ledger"])), "missing", "absent settlement ledger")
    refused("original", lambda m: m["reads"]["get_lot_1"].__setitem__("payout_id", True),
            "mismatch", "boolean W ID")
    refused("original", lambda m: m["balances_at_collection"].__setitem__("seller", 0),
            "mismatch", "balance that is not this receipt")
    try:
        loads_strict('{"a": 1, "a": 2}', "plant")
        raise SystemExit("replay self-test failed: duplicate JSON key accepted")
    except ReplayCheck as e:
        check(str(e).startswith("mismatch:"), "duplicate key class")
    print("self-test ok: three manifest-bound runs, cross-run and same-amount "
          "substitutions refused, missing and mismatch kept apart")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", choices=sorted(RUNS), default="original",
                    help="which named captured run (default: original)")
    ap.add_argument("--live", action="store_true", help="add current testnet reads")
    ap.add_argument("--lot", type=int, default=1, help="known lot id for --live")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        self_test()
        return
    try:
        contract, source = replay(args.run, *load_run(args.run))
    except ReplayCheck as e:
        raise SystemExit(f"replay refused run {args.run!r}: {e}")
    if args.live:
        live(contract, source, args.lot)


if __name__ == "__main__":
    main()
