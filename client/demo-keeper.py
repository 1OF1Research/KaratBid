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
import argparse, json, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from journey import Journey, Stop, TESTNET_PASSPHRASE, check_private_dir, cli_args, run  # noqa: E402


# The client records WASM under its build labels; contracts carry their
# full names. One explicit mapping, tested below: an earlier form looked
# the contract names up in the WASM table directly, so only KaratBid's
# code entry was ever selected for extension.
WASM_FOR = {"labelled_mock": "mock", "payout_account": "payout", "karatbid": "karatbid"}
CONTRACTS = ("karatbid", "labelled_mock", "payout_account", "testdollar")


def validate_record(record):
    """Fail closed on a missing or mismatched journey record.

    Returns the WASM digest for each contract that has one. TESTDOLLAR is
    an asset contract and has no uploaded code entry, by name.
    """
    if not isinstance(record, dict):
        raise Stop("journey.json is not an object")
    if record.get("network_passphrase") != TESTNET_PASSPHRASE:
        raise Stop("journey.json is not the named Stellar testnet")
    contracts, accounts, wasm = (record.get(k) for k in ("contracts", "accounts", "wasm"))
    if not isinstance(contracts, dict) or not set(CONTRACTS) <= set(contracts) \
            or set(contracts) - set(CONTRACTS) - {"reference_token_id_only"}:
        raise Stop("journey.json contract set moved")
    if not isinstance(accounts, dict) or set(accounts) != \
            {"admin", "seller", "refiner_a", "refiner_b"}:
        raise Stop("journey.json account set moved")
    for name in CONTRACTS:
        if not re.fullmatch(r"C[A-Z2-7]{55}", contracts[name] or ""):
            raise Stop(f"journey.json {name} is not a contract id")
    for name, value in accounts.items():
        if not re.fullmatch(r"G[A-Z2-7]{55}", value or ""):
            raise Stop(f"journey.json {name} is not an account id")
    if not isinstance(wasm, dict) or set(wasm) != set(WASM_FOR.values()):
        raise Stop("journey.json WASM labels moved; expected mock, payout, karatbid")
    mapped = {}
    for contract, label in WASM_FOR.items():
        if not re.fullmatch(r"[0-9a-f]{64}", wasm[label] or ""):
            raise Stop(f"journey.json {label} WASM digest shape")
        mapped[contract] = wasm[label]
    txs = record.get("transactions")
    settle = txs.get("settle") if isinstance(txs, dict) else None
    if not isinstance(settle, dict) or not re.fullmatch(r"[0-9a-f]{64}", settle.get("hash") or "") \
            or not isinstance(settle.get("ledger"), int):
        raise Stop("journey.json has no exact settlement hash and ledger")
    return mapped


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
        sample = {
            "network_passphrase": TESTNET_PASSPHRASE,
            "contracts": {n: "C" + c * 55 for n, c in
                          zip(CONTRACTS, "ABCD")},
            "accounts": {n: "G" + c * 55 for n, c in
                         zip(("admin", "seller", "refiner_a", "refiner_b"), "EFGH")},
            "wasm": {"mock": "1" * 64, "payout": "2" * 64, "karatbid": "3" * 64},
            "transactions": {"settle": {"hash": "4" * 64, "ledger": 7}},
        }
        mapped = validate_record(sample)
        assert mapped == {"labelled_mock": "1" * 64, "payout_account": "2" * 64,
                          "karatbid": "3" * 64}, mapped
        for broken in ({**sample, "wasm": {"karatbid": "3" * 64}},
                       {**sample, "network_passphrase": "other"},
                       {**sample, "transactions": {}},
                       {**sample, "contracts": {**sample["contracts"],
                                                "testdollar": "G" + "A" * 55}}):
            try:
                validate_record(broken)
            except Stop:
                continue
            raise SystemExit("a mismatched record was accepted")
        print(f"self-test ok: WASM mapping selects all three code entries, "
              f"mismatched records refused; {note}")
        return
    if not cfg.private_dir:
        ap.error("--private-dir is required")
    cfg.private = check_private_dir(cfg.private_dir)
    record_path = cfg.private / "journey.json"
    if not record_path.exists():
        raise Stop("no journey.json in this private directory; the keeper never "
                   "falls back to another run's manifest")
    if cfg.network_passphrase != TESTNET_PASSPHRASE:
        raise Stop("labelled-mock demo keeper; only the named Stellar testnet")
    record = json.loads(record_path.read_text())
    wasm_for = validate_record(record)
    contracts = record["contracts"]
    if not cfg.execute:
        print("Dry run, no network writes. With --execute and a dated price this would:")
        print("  1. preserve the settle event into event-proof.json if still retained")
        print(f"  2. re-seed the labelled mock {contracts['labelled_mock']}")
        print(f"  3. extend TTL {cfg.ledgers} ledgers: four instances, the three "
              f"mapped code entries {sorted(wasm_for)}, up to {cfg.max_lots} lot entries")
        print("  4. read live_reference and the known lots back and log keeper.jsonl")
        return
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
    if admin != record["accounts"]["admin"] or \
            j.keys["seller"].public_key != record["accounts"]["seller"]:
        raise Stop("the private keys are not this journey record's accounts")
    kb, mock = contracts["karatbid"], contracts["labelled_mock"]

    proof = cfg.private / "event-proof.json"
    settle = record["transactions"]["settle"]
    if not proof.exists():
        events = j.server.get_events(
            start_ledger=settle["ledger"], end_ledger=settle["ledger"] + 1,
            filters=[EventFilter(contract_ids=[contracts["testdollar"]])]).events
        dumped = [e.model_dump(mode="json") for e in events]
        matching = [e for e in dumped
                    if (e.get("txHash") or e.get("tx_hash")) == settle["hash"]
                    and (e.get("contractId") or e.get("contract_id"))
                    == contracts["testdollar"]]
        if len(matching) == 1:
            proof.write_text(json.dumps(
                {"settle": settle, "events": matching}, indent=2))
        elif dumped:
            raise Stop("retained token events in the settlement ledger do not "
                       "hold exactly this settlement; refusing to preserve a guess")
        else:
            print("settle events no longer retained by RPC; journey.json stays the record")

    config = j.read("admin", kb, "config")
    if (config.get("admin"), config.get("oracle"), config.get("settlement_token")) != \
            (admin, mock, contracts["testdollar"]) \
            or j.read("admin", contracts["payout_account"], "owner") != record["accounts"]["seller"]:
        raise Stop("the deployed config or payout owner is not this record's")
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
        if name in wasm_for:      # TESTDOLLAR has no uploaded code entry
            extend(f"keeper-ttl-{name}-wasm", "--wasm-hash", wasm_for[name])
    # v1 has no counter: the caller names how many known lots to touch.
    known_lots = list(range(1, cfg.max_lots + 1))
    for lot_id in known_lots:
        extend(f"keeper-ttl-lot-{lot_id}", "--id", kb, "--key-xdr", lot_key_xdr(lot_id),
               "--durability", "persistent")
    live = j.read("admin", kb, "live_reference")
    lots = {str(i): j.read("admin", kb, "get_lot", "--lot_id", str(i))
            for i in known_lots}
    entry = {"at_unix": int(time.time()), "price_raw": cfg.price_raw,
             "price_timestamp": cfg.price_timestamp, "live_reference": live,
             "lots_read_back": lots,
             "known_lots_touched": known_lots, "transactions": j.record["transactions"],
             "bound": "labelled mock re-seeded from a caller-supplied dated read"}
    with (cfg.private / "keeper.jsonl").open("a") as f:
        f.write(json.dumps(entry) + "\n")
    print(f"keeper pass recorded: live_reference={live}, lots {known_lots} "
          f"read back; this is one dated pass, not an uptime promise")


if __name__ == "__main__":
    try:
        main()
    except Stop as e:
        print(f"stopped: {e}", file=sys.stderr)
        sys.exit(1)
