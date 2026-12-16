#!/usr/bin/env python3
"""One keyless judge path: replay a named KaratBid run, then optionally
read current testnet state for a known lot.

  python3 scripts/replay.py                       # original run, offline
  python3 scripts/replay.py --run client          # client summary (raw
                                                  # receipts: verify-journey)
  python3 scripts/replay.py --run original --live --lot 1
                                                  # plus current reads
  python3 scripts/replay.py --self-test           # offline checks

No keys, nothing signed, no wallet. Captured history, recalculation and
current state are kept apart and labelled; a failed current read never
rewrites history. v1 has no events of its own, no counters and no lot
enumeration, so live reads take a known lot id and then walk every batch
and offer of that lot. A losing offer still stored as Live does not make
an open batch. The separate offline verifier is scripts/verify-journey.py.
Truth labels: $0 Stellar testnet, fresh controlled accounts, a labelled
mock, valueless TESTDOLLAR, synthetic offers; no users, pilot, escrow,
custody by KaratBid, assay or commercial compliance are claimed.
"""
import argparse, json, shutil, subprocess, time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNS = {"original": ROOT / "evidence/2026-12-16/manifest.json",
        "client": ROOT / "evidence/2026-12-16/client-journey.json"}
PASSPHRASE = "Test SDF Network ; September 2015"
RPC = "https://soroban-testnet.stellar.org"


def check(cond, message):
    if not cond:
        raise SystemExit(f"replay check failed: {message}")


def money(units):
    units = int(units)
    return f"{'-' if units < 0 else ''}{abs(units) // 10_000_000:,}.{abs(units) % 10_000_000:07d}"


def when(ts):
    return datetime.fromtimestamp(int(ts), timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def reference(price_raw, karat, gross_mg):  # contract arithmetic, floored
    return int(price_raw) * int(gross_mg) * int(karat) * 10_000 // (24 * 311_034_768 * 10)


def quoted_net(ref, o):
    return (ref * int(o["payout_bps"]) // 10_000 - int(o["refining"])
            - int(o["handling"]) - int(o["assay"]))


def eligibility(lot, batch, offer, now):
    """Why an offer can or cannot rank now; mirrors best_offer in v1."""
    if lot.get("cancelled"):
        return "ineligible: lot cancelled"
    if batch.get("status") != "Open":
        return f"ineligible: batch is {batch.get('status')}, not Open"
    if now >= int(lot["expires_at"]):
        return "ineligible: lot expired"
    if offer.get("status") != "Live":
        return f"ineligible: stored status {offer.get('status')}"
    if now >= int(offer["expires_at"]):
        return "ineligible: offer expired"
    return "eligible: Live, unexpired, on an Open batch"


def replay_original(m):
    lot = m["reads"]["get_lot_1"]
    print(f"\nCaptured replay, run 'original' (collected {m['collected_at_utc']}, "
          f"journey 2026-12-16, KaratBid {m['contracts']['karatbid']}):")
    print("  Controlled testnet, labelled mock, TESTDOLLAR has no value, "
          "synthetic offers, one settled batch. The mock cannot authenticate its seed.")
    print(f"  Mock snapshot {lot['snapshot_price_raw']} raw (8dp USD per XAUM token, "
          f"never spot melt) at {when(lot['snapshot_timestamp'])}; lot 1 created "
          f"{when(lot['created_at'])}, price age "
          f"{lot['created_at'] - lot['snapshot_timestamp']}s of 43200, expiring "
          f"{when(lot['expires_at'])} (one day here; v1 maximum 14 days).")
    offers = {}
    for i, batch in enumerate(lot["batches"]):
        ref = reference(lot["snapshot_price_raw"], batch["karat"], batch["gross_mg"])
        check(ref == int(batch["reference"]), "reference does not recompute")
        print(f"  Batch {i}: {batch['karat']}k, {batch['gross_mg']:,} mg, status "
              f"{batch['status']}, accepted offer {batch['accepted_offer']}. "
              f"Reference {money(ref)} TESTDOLLAR ({ref} units), recomputed.")
        for oid in m["reads"].get(f"batch_offers_1_{i}", []):
            o = m["reads"][f"get_offer_{oid}"]
            offers[oid] = o
            check(quoted_net(ref, o) == int(o["net"]), f"offer {oid} net")
            print(f"    Offer {oid}: {o['payout_bps']} bps less refining "
                  f"{money(o['refining'])}, handling {money(o['handling'])}, assay "
                  f"{money(o['assay'])} = quoted net {money(o['net'])} TESTDOLLAR "
                  f"({o['net']} units), expires {when(o['expires_at'])}, stored "
                  f"status {o['status']}; {eligibility(lot, batch, o, int(time.time()))}.")
    a, b = offers[1], offers[2]
    ref = int(lot["batches"][0]["reference"])
    print(f"  Decision: A's three extra percentage points add "
          f"{money(ref * 9500 // 10000 - ref * 9200 // 10000)} after flooring, but its "
          f"deductions are {money(int(a['refining']) - int(b['refining']))} higher, so "
          f"B leads by {money(int(b['net']) - int(a['net']))} TESTDOLLAR. A controlled "
          f"quote comparison, never a customer saving. Ranking is advisory; the "
          f"seller chose B. Best offer after the sale: "
          f"{m['reads']['best_offer_after_sale']} (none).")
    tx = {t["label"]: t for t in m["transactions"]}
    ev = m["settle_events"][0]
    check(lot["batches"][0]["status"] == "Sold" and b["status"] == "Settled",
          "sold/settled states")
    print(f"  Receipt: batch Sold, offer 2 Settled, settle {tx['settle']['hash']} "
          f"ledger {tx['settle']['ledger']}; transfer event in ledger {ev['ledger']} "
          f"to the seller's W payout {lot['payout_strkey']} (W ID {lot['payout_id']}, "
          f"attribution only: pooled, neither unique nor a sub-balance), amount "
          f"{b['net']} units. Owner withdrawal {tx['withdraw']['hash']} ledger "
          f"{tx['withdraw']['ledger']}.")
    print(f"  Balances at collection: {m['balances_at_collection']}. Upgrade proposed "
          f"and cancelled, never carried out on chain (nonce "
          f"{m['reads']['upgrade_nonce']}, pending {m['reads']['pending_upgrade']}).")
    ttl = m["storage_lifetimes_at_collection"]
    print(f"  Storage lifetimes at ledger {ttl['latest_ledger']}: " + ", ".join(
        f"{k} until {v['live_until_ledger']}" for k, v in ttl["entries"].items()
        if isinstance(v, dict)) + ". Current availability is a separate read below.")
    return m["contracts"]["karatbid"], m["accounts"]["admin"]


def replay_client(c):
    print(f"\nCaptured summary, run 'client' (KaratBid {c['contracts']['karatbid']}):")
    print("  A second controlled testnet journey, labelled mock, valueless "
          "TESTDOLLAR, synthetic offers. This file is a client summary, not a "
          "full receipt: hashes and selected outputs, no raw envelopes, event "
          "or final-state reads, and the price and timestamp are not in this "
          "JSON. It is never merged with the original run.")
    print(f"  Lot {c['lot_id']}, reference {money(c['reference'])} TESTDOLLAR, "
          f"offers {c['offers']}, best offer {c['best_offer']}, net "
          f"{money(c['net'])} TESTDOLLAR, W payout {c['w_payout']} "
          f"(W ID {c['to_muxed_id']}).")
    for label in ("settle", "withdraw"):
        t = c["transactions"][label]
        print(f"  {label}: {t['hash']}" + (f" ledger {t['ledger']}" if "ledger" in t else ""))
    print(f"  Reported balances: {c['balances']}. Duplicate settle: "
          f"{c['duplicate_settle']}. Bounds: {c['bounds']}.")
    return c["contracts"]["karatbid"], c["accounts"]["admin"]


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


def live(contract, source, lot_id):
    now = int(time.time())
    print(f"\nCurrent testnet reads at {when(now)} (this machine's clock, not "
          f"ledger time) for known lot {lot_id}; simulations, no keys. v1 has "
          f"no lot enumeration:")
    lot = cli_read(contract, source, "get_lot", "--lot_id", str(lot_id))
    if not isinstance(lot, dict) or "batches" not in lot:
        print(f"  get_lot: {lot}\n  Current state not established; history above is unchanged.")
        return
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
            reason = (eligibility(lot, batch, o, now)
                      if isinstance(o, dict) and "status" in o else "state not established")
            print(f"    Offer {oid}: {o}; {reason}.")
    for fn in ("live_reference", "pending_upgrade"):
        print(f"  {fn}: {cli_read(contract, source, fn)}")


def self_test():
    check(money(80_997_305_471) == "8,099.7305471", "money")
    check(money(184_247_917_0) == "184.2479170", "lead")
    check(reference(367_369_500_000, 18, 100_000) == 88_584_027_686, "reference")
    lot = {"cancelled": False, "expires_at": 200}
    live_o = {"status": "Live", "expires_at": 200}
    check(eligibility(lot, {"status": "Open"}, live_o, 100).startswith("eligible"), "eligible")
    # The recorded shape: a losing offer stored Live on a Sold batch.
    check("batch is Sold" in eligibility(lot, {"status": "Sold"}, live_o, 100), "sold batch")
    check("offer expired" in eligibility(lot, {"status": "Open"},
          {"status": "Live", "expires_at": 50}, 100), "expired offer")
    check("not found" in cli_read("C", "G", "get_lot", cli="")["unavailable"], "missing CLI")
    import os, tempfile
    with tempfile.TemporaryDirectory() as d:  # a CLI that hangs, and one that fails
        for name, body in (("hang", "sleep 5"), ("fail", "echo archived entry >&2; exit 3")):
            f = Path(d) / name; f.write_text(f"#!/bin/sh\n{body}\n"); os.chmod(f, 0o755)
        check("timeout" in cli_read("C", "G", "get_lot", cli=str(Path(d)/"hang"),
              timeout=1)["unavailable"], "timeout shape")
        check("archived/unavailable" in cli_read("C", "G", "get_lot",
              cli=str(Path(d)/"fail")), "archived shape")
    for name, path in RUNS.items():
        check(path.exists(), f"run {name} file")
    print("self-test ok")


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
    data = json.loads(RUNS[args.run].read_text())
    contract, source = (replay_original if args.run == "original" else replay_client)(data)
    if args.live:
        live(contract, source, args.lot)


if __name__ == "__main__":
    main()
