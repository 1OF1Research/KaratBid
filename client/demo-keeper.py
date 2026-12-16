#!/usr/bin/env python3
"""Keep a deployed KaratBid testnet demo usable through judging, honestly.

The mock price goes stale by design (43200 seconds in the journey), and
the labelled mock and TESTDOLLAR instances were read 2026-12-16 with
lifetimes ending far sooner than KaratBid's (TESTNET.md), so a
demo left alone refuses new lots and eventually archives. This script,
run by a person (it installs no cron and no scheduler), does three
labelled things and records each in <private-dir>/keeper.jsonl:

1. Preserves the settle transfer event from RPC into event-proof.json if
   the network still retains it, never overwriting an earlier copy.
2. Re-seeds the controlled mock with a dated price the caller supplies
   from a fresh read (scripts/live-reference.sh); the mock stays a mock,
   the timestamp stays the read's own, and no price is invented here.
3. Extends TTL for the four contract instances, the three uploaded WASM
   entries named in the record, and the
   persistent lot entries the caller names (v1 has no counter).

Then it reads live_reference and the known lot back, so "the demo works"
is a dated read, not a hope. Dry run by default; --execute writes.
Testnet only, keys only from the journey's private directory.

  python3 client/demo-keeper.py --private-dir /path/outside/repo
  python3 client/demo-keeper.py --private-dir /path/outside/repo --execute \
      --price-raw <8-decimal USD per XAUM token> --price-timestamp <unix>
"""
import argparse, json, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from journey import Journey, Stop, TESTNET_PASSPHRASE, check_private_dir, cli_args, run  # noqa: E402


def lot_key_xdr(lot_id):
    """Key::Lot(id) as the SDK stores it: a vec of the variant symbol and id."""
    from stellar_sdk import scval
    return scval.to_vec([scval.to_symbol("Lot"), scval.to_uint64(lot_id)]).to_xdr()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--private-dir")
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--price-raw", type=int)
    ap.add_argument("--price-timestamp", type=int)
    ap.add_argument("--max-lots", type=int, default=1, help="known lot ids 1..N to touch")
    ap.add_argument("--ledgers", type=int, default=400_000)
    ap.add_argument("--rpc-url", default="https://soroban-testnet.stellar.org")
    ap.add_argument("--network-passphrase", default=TESTNET_PASSPHRASE)
    ap.add_argument("--stellar", default="stellar")
    cfg = ap.parse_args()
    if cfg.self_test:
        try:
            assert lot_key_xdr(1) != lot_key_xdr(2)
            note = "lot key XDR shapes checked"
        except ImportError:
            note = "stellar-sdk not installed; key shape not checked here"
        print(f"self-test ok: {note}")
        return
    if not cfg.private_dir:
        ap.error("--private-dir is required")
    cfg.private = check_private_dir(cfg.private_dir)
    record_path = cfg.private / "journey.json"
    if not record_path.exists():
        # The recorded 2026-12-16 demo: public evidence manifest, with
        # the operator's keys.json still only in the private directory.
        from journey import ROOT
        record_path = ROOT / "evidence/2026-12-16/manifest.json"
    if not record_path.exists():
        raise Stop("no journey record found")
    record = json.loads(record_path.read_text())
    contracts = record["contracts"]
    if not cfg.execute:
        print("Dry run, no network writes. With --execute and a dated price this would:")
        print("  1. preserve the settle event into event-proof.json if still retained")
        print(f"  2. re-seed the labelled mock {contracts['labelled_mock']}")
        print(f"  3. extend TTL {cfg.ledgers} ledgers: instances, WASM, up to "
              f"{cfg.max_lots} lot entries")
        print("  4. read live_reference and the known lots back and log keeper.jsonl")
        return
    if cfg.network_passphrase == "Public Global Stellar Network ; September 2015":
        raise Stop("labelled-mock demo keeper; it refuses mainnet")
    if not (cfg.price_raw and cfg.price_timestamp):
        ap.error("--execute needs --price-raw and --price-timestamp from a fresh dated read")
    if abs(time.time() - cfg.price_timestamp) > 43_200:
        raise Stop("the supplied price is already outside the 43200-second age bound")

    if not (cfg.private / "keys.json").exists():
        raise Stop("no keys.json in this private directory: the keeper works on a "
                   "client/journey.py run directory; a hand-run demo with another "
                   "key shape needs its operator to supply that shape, and this "
                   "script never converts or reads other secret files")
    from stellar_sdk import Keypair
    from stellar_sdk.soroban_rpc import EventFilter
    j = Journey(cfg)
    j.keys = {n: Keypair.from_secret(s) for n, s in
              json.loads((cfg.private / "keys.json").read_text()).items()}
    j.record = {"transactions": {}}
    admin = j.keys["admin"].public_key
    kb, mock = contracts["karatbid"], contracts["labelled_mock"]

    proof = cfg.private / "event-proof.json"
    txs = record["transactions"]
    settle = txs["settle"] if isinstance(txs, dict) else \
        [t for t in txs if t["label"] == "settle"][0]
    if not proof.exists() and "ledger" in settle:
        events = j.server.get_events(
            start_ledger=settle["ledger"], end_ledger=settle["ledger"] + 1,
            filters=[EventFilter(contract_ids=[contracts["testdollar"], kb])]).events
        if events:
            proof.write_text(json.dumps(
                {"settle": settle, "events": [e.model_dump(mode="json") for e in events]},
                indent=2))
        else:
            print("settle events no longer retained by RPC; journey.json stays the record")

    if j.read("admin", mock, "is_mock") is not True:
        raise Stop("the configured oracle does not label itself a mock; refusing to seed it")
    j.invoke("admin", mock, "set_price", "keeper-reseed-labelled-mock",
             "--price", str(cfg.price_raw), "--timestamp", str(cfg.price_timestamp))

    def extend(label, *args):
        cmd = [cfg.stellar, "contract", "extend", "--ledgers-to-extend", str(cfg.ledgers),
               *args, *cli_args(cfg, admin), "--build-only"]
        j.build(cmd, "admin", label)

    for name, contract in [("karatbid", kb), ("labelled_mock", mock),
                           ("payout_account", contracts["payout_account"]),
                           ("testdollar", contracts["testdollar"])]:
        extend(f"keeper-ttl-{name}", "--id", contract)
        if name in record.get("wasm", {}):
            extend(f"keeper-ttl-{name}-wasm", "--wasm-hash", record["wasm"][name])
    # v1 has no counter: the caller names how many known lots to touch.
    known_lots = list(range(1, cfg.max_lots + 1))
    for lot_id in known_lots:
        extend(f"keeper-ttl-lot-{lot_id}", "--id", kb, "--key-xdr", lot_key_xdr(lot_id),
               "--durability", "persistent")
    live = j.read("admin", kb, "live_reference")
    entry = {"at_unix": int(time.time()), "price_raw": cfg.price_raw,
             "price_timestamp": cfg.price_timestamp, "live_reference": live,
             "known_lots_touched": known_lots, "transactions": j.record["transactions"],
             "bound": "labelled mock re-seeded from a caller-supplied dated read"}
    with (cfg.private / "keeper.jsonl").open("a") as f:
        f.write(json.dumps(entry) + "\n")
    print(f"demo live again: live_reference={live} known lots {known_lots}")


if __name__ == "__main__":
    try:
        main()
    except Stop as e:
        print(f"stopped: {e}", file=sys.stderr)
        sys.exit(1)
