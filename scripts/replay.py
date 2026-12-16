#!/usr/bin/env python3
"""Keyless replay of the 2026-12-16 journey, and a known-lot viewer.

  python3 scripts/replay.py                 # captured history, offline
  python3 scripts/replay.py --live --lot 1  # plus current testnet reads
                                            # (stellar CLI simulations)

Captured history, recalculation and current state are kept apart and
labelled. v1 has no events of its own and no counters, so the viewer
takes a known lot id; a current best_offer of zero after a sale is
correct, a stored losing offer may still read Live, and failed or
unavailable reads are shown as such. No keys, nothing signed.
"""
import argparse, json, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from importlib import import_module  # noqa: E402
verify_journey = import_module("verify-journey")


def money(units):
    return f"{units // 10_000_000:,}.{units % 10_000_000:07d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--lot", type=int, default=1)
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    m = json.loads(verify_journey.MANIFEST.read_text())
    verify_journey.verify(m)
    lot, a, b = m["reads"]["get_lot_1"], m["reads"]["get_offer_1"], m["reads"]["get_offer_2"]
    ref = int(lot["batches"][0]["reference"])
    print(f"\nCaptured history (collected {m['collected_at_utc']}, journey 2026-12-16):")
    print("  Controlled testnet, labelled mock, TESTDOLLAR has no value, one settled batch.")
    print(f"  Mock snapshot {lot['snapshot_price_raw']} (8dp USD per XAUM token, never spot "
          f"melt) at {lot['snapshot_timestamp']}; lot 1 created {lot['created_at']}, "
          f"price age {lot['created_at'] - lot['snapshot_timestamp']}s of 43200.")
    print(f"  18k, 100,000 mg. Reference {money(ref)} TESTDOLLAR ({ref} units).")
    for name, o in [("A", a), ("B", b)]:
        print(f"  Offer {name}: {o['payout_bps']} bps less {money(int(o['refining']))} "
              f"refining = quoted net {money(int(o['net']))} ({o['net']} units), "
              f"stored status {o['status']}.")
    print(f"  Recalculation: A's three extra points are worth "
          f"{money(ref * 9500 // 10000 - ref * 9200 // 10000)} after flooring, less than "
          f"its 450.0000000 extra deductions, so B ranked "
          f"{money(int(b['net']) - int(a['net']))} higher. Ranking is advisory; "
          f"the seller chose B.")
    settle = [t for t in m["transactions"] if t["label"] == "settle"][0]
    withdraw = [t for t in m["transactions"] if t["label"] == "withdraw"][0]
    print(f"  Settle {settle['hash']} ledger {settle['ledger']}: RPC transfer event "
          f"to_muxed_id=1, amount {b['net']}. Withdraw {withdraw['hash']}.")
    print(f"  Balances at collection: {m['balances_at_collection']}")
    ttl = m["storage_lifetimes_at_collection"]
    print(f"  Storage lifetimes at ledger {ttl['latest_ledger']}: " + ", ".join(
        f"{k} until {v['live_until_ledger']}" for k, v in ttl["entries"].items()
        if isinstance(v, dict)))
    if args.self_test:
        assert money(80_997_305_471) == "8,099.7305471"
        print("self-test ok")
        return
    if args.live:
        print(f"\nCurrent testnet reads for known lot {args.lot} (simulations, no keys):")
        kb = m["contracts"]["karatbid"]
        for fn, fn_args in [("get_lot", ["--lot_id", str(args.lot)]),
                            ("batch_offers", ["--lot_id", str(args.lot), "--batch_index", "0"]),
                            ("best_offer", ["--lot_id", str(args.lot), "--batch_index", "0"]),
                            ("live_reference", []), ("pending_upgrade", [])]:
            print(f"  {fn}: {verify_journey.cli_read(kb, fn, *fn_args)}")


if __name__ == "__main__":
    main()
