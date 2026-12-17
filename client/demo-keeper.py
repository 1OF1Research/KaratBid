#!/usr/bin/env python3
"""Keep a deployed KaratBid testnet demo usable through judging, honestly.

The mock price goes stale by design (43200 seconds in the journey), and
the labelled mock and TESTDOLLAR instances were read 2026-12-16 with
lifetimes ending far sooner than KaratBid's (TESTNET.md), so a demo left
alone refuses new lots and eventually archives. This script, run by a
person (it installs no cron and no scheduler), does labelled things and
records each pass, partial ones included, in <private-dir>/keeper.jsonl:

1. Verifies the exact named testnet and protocol, the journey record
   whole (pinned WASM digests, no fallback to another run), all four
   keys against the record's accounts, the deployed config, payout
   owner, mock label and TESTDOLLAR label, and requires exactly the
   matching settle transfer event from RPC, preserved into
   event-proof.json without overwriting an earlier copy.
2. Reads actual storage lifetimes, then extends every present entry
   that needs it: four contract instances, three code entries, the
   known lot, both offers, the batch offer list and the contract
   TESTDOLLAR balance entries. An absent required entry stops the pass
   named as archived or missing; extension is not restoration, and
   this script does not restore. The KaratBid balance entry may be
   absent because KaratBid never held funds; that is recorded, not
   invented. Classic account trustlines have no TTL to extend.
3. Re-seeds the controlled mock from a dated source record
   (scripts/live-reference.sh), re-validated against ledger time; the
   mock stays a mock and no price is invented or re-dated here.
4. Reads lifetimes again and asserts the intended lifetime for every
   extended entry (its extension ledger plus the named ledgers, as a
   floor: the mock's own set_price may lengthen its instance, nothing may
   shorten), no present entry shortened, no absent entry invented. The
   owner, whole configuration, sold lot, both offers, batch list, nonce,
   pending upgrade and balances are read before the pass and again after
   it, and must be unchanged; only lifetimes and the mock observation may
   move. The pass journal is reconciled against its recorded transactions.

Every write goes through the journey client's intent checks, private
journal (expected hash before send) and reconcile-by-hash rule; nothing
is blindly retried and no secret enters a record or a command line. One
dated pass is one dated pass, never an uptime promise. Dry run by
default; --execute writes. Testnet only, keys only from the journey's
private directory, other key shapes refused plainly and never converted.

Honest boundary for later edits: the before/after unchanged-state
assertions, intended-lifetime floor, partial-read naming and journal
reconciliation added after the recorded run 3 keeper pass are covered by
the local self-tests below only. That pass did not demonstrate the changed
behaviour, and no later keeper pass is claimed here.

  python3 client/demo-keeper.py --private-dir /path/outside/repo
  python3 client/demo-keeper.py --private-dir /path/outside/repo --execute \
      --source-record source-record.json
"""
import argparse, hashlib, json, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from journey import (FRIENDBOT_URL, HORIZON_URL, Journey, PROTOCOL, REFERENCE_TOKEN,  # noqa: E402
                     RPC_URL, Stop, TESTNET_PASSPHRASE, WASMS, check_private_dir,
                     cli_args, decode_scval, read_journal, reconcile_journal, rpc_call,
                     select_settle_event, strict_int, validate_source_record, write_private)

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
    if record.get("network_passphrase") != TESTNET_PASSPHRASE or \
            record.get("rpc_url", RPC_URL) != RPC_URL:
        raise Stop("journey.json is not the named Stellar testnet at its pinned RPC")
    if record.get("status", "complete") != "complete":
        raise Stop(f"journey.json status is {record.get('status')!r}, not a complete run")
    contracts, accounts, wasm = (record.get(k) for k in ("contracts", "accounts", "wasm"))
    if not isinstance(contracts, dict) or not set(CONTRACTS) <= set(contracts) \
            or set(contracts) - set(CONTRACTS) - {"reference_token_id_only"}:
        raise Stop("journey.json contract set moved")
    if contracts.get("reference_token_id_only", REFERENCE_TOKEN) != REFERENCE_TOKEN:
        raise Stop("journey.json reference token is not the pinned XAUM identifier")
    if not isinstance(accounts, dict) or set(accounts) != \
            {"admin", "seller", "refiner_a", "refiner_b"}:
        raise Stop("journey.json account set moved")
    for name in CONTRACTS:
        if not re.fullmatch(r"C[A-Z2-7]{55}", contracts[name] or ""):
            raise Stop(f"journey.json {name} is not a contract id")
    for name, value in accounts.items():
        if not re.fullmatch(r"G[A-Z2-7]{55}", value or ""):
            raise Stop(f"journey.json {name} is not an account id")
    if len(set(accounts.values())) != 4 or len({contracts[n] for n in CONTRACTS}) != 4:
        raise Stop("journey.json accounts or contracts are not distinct")
    if not isinstance(wasm, dict) or set(wasm) != set(WASM_FOR.values()):
        raise Stop("journey.json WASM labels moved; expected mock, payout, karatbid")
    mapped = {}
    for contract, label in WASM_FOR.items():
        if wasm[label] != WASMS[label][2]:
            raise Stop(f"journey.json {label} WASM is not the pinned release digest")
        mapped[contract] = wasm[label]
    txs = record.get("transactions")
    settle = txs.get("settle") if isinstance(txs, dict) else None
    if not isinstance(settle, dict) or not re.fullmatch(r"[0-9a-f]{64}", settle.get("hash") or "") \
            or not isinstance(settle.get("ledger"), int) or isinstance(settle.get("ledger"), bool):
        raise Stop("journey.json has no exact settlement hash and ledger")
    offers = record.get("offers")
    if record.get("lot_id") != 1 or not isinstance(offers, dict) or \
            set(offers) != {"refiner_a", "refiner_b"} or \
            not all(isinstance(v, int) and not isinstance(v, bool) and v > 0
                    for v in offers.values()) or \
            record.get("best_offer") != offers["refiner_b"] or \
            not isinstance(record.get("net"), int) or record["net"] <= 0 or \
            not re.fullmatch(r"W[A-Z2-7]+", record.get("w_payout") or ""):
        raise Stop("journey.json known lot, offers, net or W payout moved")
    return mapped


def require_lifetimes(lifetimes, required):
    """A whole lifetime read, gaps kept apart. A partial RPC answer (a
    named entry simply not in the reply) is not an absent entry, a
    mistyped lifetime is not a number, and only the one optional entry
    may be absent."""
    if not isinstance(lifetimes, dict) or set(lifetimes) != set(required):
        raise Stop(f"partial lifetime read: asked {sorted(required)}, "
                   f"got {sorted(lifetimes) if isinstance(lifetimes, dict) else lifetimes!r}")
    for name, value in lifetimes.items():
        if value is not None and (isinstance(value, bool) or not isinstance(value, int)
                                  or value <= 0):
            raise Stop(f"{name} lifetime is mistyped: {value!r}")
    absent = [n for n, needed in required.items() if needed and lifetimes[n] is None]
    if absent:
        raise Stop(f"required entries absent, archived or missing: {absent}; "
                   "extension cannot restore them and this script does not")
    return lifetimes


def check_lifetimes_after(before, after, extended_ledgers, ledgers):
    """The intended lifetime, entry by entry. An extended entry lives at
    least to its own extension ledger plus the named ledgers (a floor,
    because the mock's set_price may lengthen its own instance further);
    a present entry never shortens; an absent entry is never invented."""
    if set(before) != set(after):
        raise Stop("partial lifetime read after the pass: entry set moved")
    for name, was in before.items():
        now = after[name]
        if was is None:
            if now is not None:
                raise Stop(f"{name} was absent and now reads {now}; no entry is invented")
            continue
        if isinstance(now, bool) or not isinstance(now, int):
            raise Stop(f"{name} lifetime after the pass is {now!r}, before {was}")
        if name in extended_ledgers:
            intended = extended_ledgers[name] + ledgers
            if now < intended:
                raise Stop(f"{name} lifetime after extension is {now}, intended at "
                           f"least {intended} (extension ledger "
                           f"{extended_ledgers[name]} plus {ledgers}), before {was}")
        elif now < was:
            raise Stop(f"{name} was not extended and shortened from {was} to {now}")
    return after


STATE_FIELDS = ("config", "payout_owner", "lot", "offers", "batch_offers",
                "pending_upgrade", "upgrade_nonce", "balances")


def assert_unchanged_state(before, after):
    """Only lifetimes and the mock observation may move in a keeper pass."""
    if set(before) != set(STATE_FIELDS) or set(after) != set(STATE_FIELDS):
        raise Stop("partial state read: a keeper snapshot must carry owner, "
                   "configuration, sold lot, offers, batch list, nonce, "
                   "pending state and balances, whole")
    changed = [k for k in STATE_FIELDS if before[k] != after[k]]
    if changed:
        raise Stop(f"keeper pass changed state it must not touch: {changed}; "
                   "before " + repr({k: before[k] for k in changed})[:400] +
                   " after " + repr({k: after[k] for k in changed})[:400])
    return list(STATE_FIELDS)


def scval_key(*parts):
    from stellar_sdk import scval
    return scval.to_vec(list(parts))


def entries_for(record, wasm_for):
    """Name -> (ledger key, CLI extend arguments, required)."""
    from stellar_sdk import Address, scval, xdr
    contracts = record["contracts"]
    kb, dollar = contracts["karatbid"], contracts["testdollar"]

    def data(contract, key):
        return xdr.LedgerKey(
            type=xdr.LedgerEntryType.CONTRACT_DATA,
            contract_data=xdr.LedgerKeyContractData(
                contract=Address(contract).to_xdr_sc_address(), key=key,
                durability=xdr.ContractDataDurability.PERSISTENT))

    def persistent(contract, key):
        return ["--id", contract, "--key-xdr", key.to_xdr(), "--durability", "persistent"]

    out = {}
    instance = xdr.SCVal(type=xdr.SCValType.SCV_LEDGER_KEY_CONTRACT_INSTANCE)
    for name in CONTRACTS:
        out[f"{name}-instance"] = (data(contracts[name], instance),
                                   ["--id", contracts[name]], True)
    for name, digest in wasm_for.items():
        out[f"{name}-code"] = (
            xdr.LedgerKey(type=xdr.LedgerEntryType.CONTRACT_CODE,
                          contract_code=xdr.LedgerKeyContractCode(
                              hash=xdr.Hash(hash=bytes.fromhex(digest)))),
            ["--wasm-hash", digest], True)
    known = {"lot-1": scval_key(scval.to_symbol("Lot"), scval.to_uint64(1)),
             "batch-offers-1-0": scval_key(scval.to_symbol("BatchOffers"),
                                           scval.to_uint64(1), scval.to_uint32(0))}
    for who, offer_id in record["offers"].items():
        known[f"offer-{offer_id}-{who}"] = scval_key(scval.to_symbol("Offer"),
                                                     scval.to_uint64(offer_id))
    for name, key in known.items():
        out[name] = (data(kb, key), persistent(kb, key), True)
    for name, contract, required in (("payout", contracts["payout_account"], True),
                                     ("karatbid", kb, False)):
        key = scval_key(scval.to_symbol("Balance"), scval.to_address(contract))
        out[f"testdollar-balance-{name}"] = (data(dollar, key),
                                             persistent(dollar, key), required)
    return out


def read_lifetimes(server, entries):
    got = server.get_ledger_entries([key for key, _, _ in entries.values()])
    by_key = {e.key: e.live_until_ledger for e in got.entries or []}
    return got.latest_ledger, {name: by_key.get(key.to_xdr())
                               for name, (key, _, _) in entries.items()}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--private-dir")
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--source-record", help="dated JSON record from scripts/live-reference.sh")
    ap.add_argument("--price-raw", type=int, help="optional cross-check of the record")
    ap.add_argument("--price-timestamp", type=int, help="optional cross-check")
    ap.add_argument("--ledgers", type=int, default=400_000)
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
    if not 0 < cfg.ledgers <= 1_000_000:
        raise Stop("--ledgers outside the named bound")
    cfg.private = check_private_dir(cfg.private_dir)
    record_path = cfg.private / "journey.json"
    if not record_path.exists():
        raise Stop("no journey.json in this private directory; the keeper never "
                   "falls back to another run's manifest")
    if (cfg.network_passphrase, cfg.rpc_url, cfg.horizon, cfg.friendbot) != \
            (TESTNET_PASSPHRASE, RPC_URL, HORIZON_URL, FRIENDBOT_URL):
        raise Stop("labelled-mock demo keeper; only the pinned named Stellar testnet")
    record = json.loads(record_path.read_text())
    wasm_for = validate_record(record)
    contracts = record["contracts"]
    if not cfg.execute:
        print("Dry run, no network. With --execute and a dated source record this would:")
        print("  1. verify testnet, deployment and exactly the matching settle event")
        print(f"  2. read lifetimes; extend present entries needing it to {cfg.ledgers} "
              "ledgers: four instances, three code entries, lot, both offers, "
              "batch list, contract balance entries")
        print(f"  3. re-seed the labelled mock {contracts['labelled_mock']} from the record")
        print("  4. read lifetimes, lot, offers, config, owner, pending, balances and "
              "live reference back; log keeper.jsonl")
        return
    if not cfg.source_record:
        ap.error("--execute needs --source-record from a fresh dated read")
    source = json.loads(Path(cfg.source_record).read_text())
    for flag, key in ((cfg.price_raw, "price_raw"), (cfg.price_timestamp, "price_timestamp")):
        if flag is not None and flag != source.get(key):
            raise Stop(f"--{key.replace('_', '-')} disagrees with the source record")
    if not (cfg.private / "keys.json").exists():
        raise Stop("no keys.json in this private directory: the keeper works on a "
                   "client/journey.py run directory; a hand-run demo with another "
                   "key shape needs its operator to supply that shape, and this "
                   "script never converts or reads other secret files")
    net = rpc_call(RPC_URL, "getNetwork")
    latest = rpc_call(RPC_URL, "getLatestLedger")
    if net.get("passphrase") != TESTNET_PASSPHRASE or net.get("protocolVersion") != PROTOCOL \
            or latest.get("protocolVersion") != PROTOCOL:
        raise Stop("RPC is not the named testnet at the intended protocol")
    source = validate_source_record(source, strict_int(latest["closeTime"], "ledger time"))

    from stellar_sdk import Keypair
    from stellar_sdk.soroban_rpc import EventFilter
    j = Journey(cfg)
    j.journal_path = cfg.private / "keeper-journal.jsonl"
    j.keys = {n: Keypair.from_secret(s) for n, s in
              json.loads((cfg.private / "keys.json").read_text()).items()}
    j.record = {"transactions": {}}
    if {n: k.public_key for n, k in j.keys.items()} != record["accounts"]:
        raise Stop("the private keys are not this journey record's four accounts")
    admin, kb, mock = record["accounts"]["admin"], contracts["karatbid"], contracts["labelled_mock"]
    dollar, seller = contracts["testdollar"], record["accounts"]["seller"]
    entry = {"at_unix": int(time.time()), "status": "incomplete",
             "source_record": source, "ledgers": cfg.ledgers,
             "transactions": j.record["transactions"],
             "bound": "one dated keeper pass on the named testnet; extension is "
                      "not restoration and this is not an uptime promise"}

    def log():
        fd = os.open(cfg.private / "keeper.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "a") as f:
            f.write(json.dumps(entry) + "\n")
            f.flush(); os.fsync(f.fileno())

    try:
        config = j.read("admin", kb, "config")
        pq_sha = hashlib.sha256(bytes.fromhex(config["upgrade_pq_key"])).hexdigest()
        if {k: config.get(k) for k in ("admin", "oracle", "reference_token",
                                       "settlement_token")} != \
                {"admin": admin, "oracle": mock, "reference_token": REFERENCE_TOKEN,
                 "settlement_token": dollar} or \
                strict_int(config.get("max_age_secs"), "max_age_secs") != 43_200 or \
                ("upgrade_pq_key_sha256" in record and
                 record["upgrade_pq_key_sha256"] != pq_sha) or \
                j.read("admin", contracts["payout_account"], "owner") != seller or \
                j.read("admin", mock, "is_mock") is not True or \
                j.read("admin", mock, "base") != {"Other": "USD"} or \
                j.read("admin", mock, "decimals") != 8 or \
                j.read("admin", dollar, "symbol") != "TESTDOLLAR" or \
                j.read("admin", dollar, "decimals") != 7:
            raise Stop("the deployed config, owner or labels are not this record's")
        settle = record["transactions"]["settle"]
        events = j.server.get_events(
            start_ledger=settle["ledger"], end_ledger=settle["ledger"] + 1,
            filters=[EventFilter(contract_ids=[dollar])]).events or []
        event = select_settle_event(events, settle["hash"])
        topics, value = [decode_scval(t) for t in event.topic], decode_scval(event.value)
        if topics != ["transfer", record["accounts"]["refiner_b"],
                      contracts["payout_account"],
                      f"TESTDOLLAR:{admin}"] or \
                value != {"amount": record["net"], "to_muxed_id": 1}:
            raise Stop(f"retained settle event is not this run's: {topics} {value}")
        entry["settle_event"] = {"topics": topics, "value": value,
                                 "ledger": event.ledger, "id": event.id}
        proof = cfg.private / "event-proof.json"
        if not proof.exists():
            write_private(proof, json.dumps(
                {"settle": settle, "event": entry["settle_event"],
                 "raw_topic_xdr": list(event.topic), "raw_value_xdr": event.value},
                indent=2) + "\n")

        def snapshot():
            return {
                "config": j.read("admin", kb, "config"),
                "payout_owner": j.read("admin", contracts["payout_account"], "owner"),
                "lot": j.read("admin", kb, "get_lot", "--lot_id", "1"),
                "offers": {str(i): j.read("admin", kb, "get_offer", "--offer_id", str(i))
                           for i in record["offers"].values()},
                "batch_offers": j.read("admin", kb, "batch_offers", "--lot_id", "1",
                                       "--batch_index", "0"),
                "pending_upgrade": j.read("admin", kb, "pending_upgrade"),
                "upgrade_nonce": j.read("admin", kb, "upgrade_nonce"),
                "balances": {n: strict_int(j.read("admin", dollar, "balance", "--id", a),
                                           f"{n} balance")
                             for n, a in {**{k: record["accounts"][k] for k in
                                             ("seller", "refiner_a", "refiner_b")},
                                          "payout": contracts["payout_account"],
                                          "karatbid": kb}.items()}}
        state_before = snapshot()
        batch = (state_before["lot"] or {}).get("batches", [{}])[0]
        if batch.get("status") != "Sold" or batch.get("accepted_offer") != record["best_offer"]:
            raise Stop(f"the known lot is not this record's sold batch: {batch}")
        entries = entries_for(record, wasm_for)
        required = {n: needed for n, (_, _, needed) in entries.items()}
        latest_ledger, before = read_lifetimes(j.server, entries)
        require_lifetimes(before, required)
        entry["lifetimes_before"] = {"latest_ledger": latest_ledger, "entries": before}
        entry["state_before"] = {**state_before, "config":
                                 {k: v for k, v in state_before["config"].items()
                                  if k != "upgrade_pq_key"}}
        extended, skipped, extended_ledgers = [], {}, {}
        for name, (key, args, _required) in entries.items():
            if before[name] is None:
                skipped[name] = "absent; KaratBid never held funds, no entry invented"
                continue
            if before[name] - latest_ledger >= cfg.ledgers:
                skipped[name] = f"already {before[name] - latest_ledger} ledgers out"
                continue
            cmd = [cfg.stellar, "contract", "extend", "--ledgers-to-extend",
                   str(cfg.ledgers), *args, *cli_args(cfg, admin), "--build-only"]
            j.build(cmd, "admin", f"keeper-ttl-{name}",
                    {"kind": "extend", "ledgers": cfg.ledgers,
                     "ledger_key_xdr": key.to_xdr()})
            extended.append(name)
            extended_ledgers[name] = strict_int(
                j.record["transactions"][f"keeper-ttl-{name}"]["ledger"],
                f"{name} extension ledger")
        entry["extended"], entry["not_extended"] = extended, skipped
        entry["extension_ledgers"] = extended_ledgers
        j.invoke("admin", mock, "set_price", "keeper-reseed-labelled-mock",
                 "--price", str(source["price_raw"]),
                 "--timestamp", str(source["price_timestamp"]),
                 args=[source["price_raw"], source["price_timestamp"]])
        latest_ledger, after = read_lifetimes(j.server, entries)
        require_lifetimes(after, required)
        entry["lifetimes_after"] = {"latest_ledger": latest_ledger, "entries": after}
        check_lifetimes_after(before, after, extended_ledgers, cfg.ledgers)
        state_after = snapshot()
        entry["state_unchanged"] = assert_unchanged_state(state_before, state_after)
        entry["journal_reconciliation"] = reconcile_journal(
            read_journal(j.journal_path), session=j.journal_session,
            transactions=j.record["transactions"])
        live = j.read("admin", kb, "live_reference")
        if (strict_int(live["price"], "live price"),
                strict_int(live["timestamp"], "live ts")) != \
                (source["price_raw"], source["price_timestamp"]):
            raise Stop("live_reference after the re-seed is not the dated record")
        config = state_after["config"]
        entry.update({
            "status": "complete", "live_reference": live,
            "lot_read_back": state_after["lot"],
            "offers_read_back": state_after["offers"],
            "batch_offers": state_after["batch_offers"],
            "config_read_back": {k: v for k, v in config.items() if k != "upgrade_pq_key"},
            "upgrade_pq_key_sha256": pq_sha,
            "payout_owner": state_after["payout_owner"],
            "pending_upgrade": state_after["pending_upgrade"],
            "upgrade_nonce": state_after["upgrade_nonce"],
            "balances": state_after["balances"]})
    except BaseException as e:
        entry["stopped"] = f"{type(e).__name__}: {e}"
        log()
        raise
    log()
    print(f"keeper pass complete and recorded: extended {entry['extended']}, "
          f"live_reference={entry['live_reference']}; one dated pass, not an "
          "uptime promise")


def self_test():
    sample = {
        "network_passphrase": TESTNET_PASSPHRASE, "rpc_url": RPC_URL, "status": "complete",
        # Public historical run-2 ids as shape fixtures only (TESTNET.md).
        "contracts": {"karatbid": "CAQ3BIKZ5QO4O5MRCO4XW5ME56T2T6G4WEMY7SYOYA2P5RWIAORJHCAA",
                      "labelled_mock": "CCUIXL2DVPZBDKNIKO2GDVJYPAP6ZSIYHQ6IKAXK2T23YXA56YP6UVSM",
                      "payout_account": "CAC6ULJZLCIFKVEWJC4GXPODFVYWJ6KTR5BRXELZ2NLGLBZXYT2563PM",
                      "testdollar": "CCZWUEKRU5SYO5F4PRNS645QAU2F7YT2MALZFGYLF75F37E6U4ZOMXPO"},
        "accounts": {"admin": "GB576BJT6HDKBIPU67LGLO53MHSBMG5ACQ57SVAKTQBYM2OQX3HAJKUX",
                     "seller": "GAH77OETJIF2BO5C4ACM6ZVPQCUC54EITZKCYBYAXPQIEIGV6OSDYSHK",
                     "refiner_a": "GC6QLQJJ5U7GO55HKECZ22DPT6Y2PO775CCL5TGP6DUZNZVBQAN6X4YL",
                     "refiner_b": "GCRJQL3KVKWFPUKDWDXMYHC53RSRD7OO47J3Q5JRS2YVU4WQLFSP3B3T"},
        "wasm": {label: WASMS[label][2] for label in WASM_FOR.values()},
        "transactions": {"settle": {"hash": "4" * 64, "ledger": 7}},
        "lot_id": 1, "offers": {"refiner_a": 1, "refiner_b": 2}, "best_offer": 2,
        "net": 5, "w_payout": "W" + "A" * 60,
    }
    mapped = validate_record(sample)
    assert set(mapped) == set(WASM_FOR) and mapped["karatbid"] == WASMS["karatbid"][2]
    for broken in ({**sample, "wasm": {"karatbid": WASMS["karatbid"][2]}},
                   {**sample, "wasm": {**sample["wasm"], "mock": "1" * 64}},
                   {**sample, "network_passphrase": "other"},
                   {**sample, "status": "incomplete"},
                   {**sample, "transactions": {}},
                   {**sample, "offers": {"refiner_a": 1}},
                   {**sample, "contracts": {**sample["contracts"],
                                            "testdollar": "G" + "A" * 55}}):
        try:
            validate_record(broken)
        except Stop:
            continue
        raise SystemExit("a mismatched record was accepted")
    # Lifetimes: partial reads, missing required entries, mistyped
    # values, wrong intended lifetime, shortening and invention, each
    # named apart. The optional absent balance stays absent.
    required = {"lot-1": True, "labelled_mock-instance": True,
                "testdollar-balance-karatbid": False}
    before = {"lot-1": 100, "labelled_mock-instance": 100,
              "testdollar-balance-karatbid": None}
    assert require_lifetimes(before, required) == before
    after = {"lot-1": 400_010, "labelled_mock-instance": 400_020,
             "testdollar-balance-karatbid": None}
    check_lifetimes_after(before, after, {"lot-1": 10}, 400_000)
    for broken in ({"lot-1": 100},                                  # partial read
                   {**before, "lot-1": None},                        # required absent
                   {**before, "lot-1": True}, {**before, "lot-1": "100"},
                   {**before, "extra": 1}):
        try:
            require_lifetimes(broken, required)
            raise AssertionError(f"lifetime read accepted {broken}")
        except Stop:
            pass
    for broken_after in ({**after, "lot-1": 400_009},                # one short
                         {**after, "labelled_mock-instance": 99},   # shortened
                         {**after, "testdollar-balance-karatbid": 5},  # invented
                         {**after, "lot-1": None}, {"lot-1": 400_010}):
        try:
            check_lifetimes_after(before, broken_after, {"lot-1": 10}, 400_000)
            raise AssertionError(f"lifetime after accepted {broken_after}")
        except Stop:
            pass
    # Unchanged state: an accidental change in any one field stops it.
    state = {"config": {"admin": "G1"}, "payout_owner": "G2",
             "lot": {"batches": [{"status": "Sold", "accepted_offer": 2}]},
             "offers": {"1": {"status": "Live"}, "2": {"status": "Settled"}},
             "batch_offers": [1, 2], "pending_upgrade": None,
             "upgrade_nonce": 1, "balances": {"seller": 5, "karatbid": 0}}
    assert assert_unchanged_state(state, json.loads(json.dumps(state))) == list(STATE_FIELDS)
    for field in STATE_FIELDS:
        moved = json.loads(json.dumps(state))
        moved[field] = "moved"
        try:
            assert_unchanged_state(state, moved)
            raise AssertionError(f"accidental {field} change accepted")
        except Stop:
            pass
    try:  # a partial snapshot is not an unchanged one
        assert_unchanged_state(state, {k: v for k, v in state.items() if k != "balances"})
        raise AssertionError("partial state read accepted")
    except Stop:
        pass
    try:  # interruption: an intent with no outcome blocks fresh writes
        reconcile_journal([{"event": "tx_intent", "session": "k",
                            "label": "keeper-ttl-lot-1", "expected_hash": "c" * 64}])
        raise AssertionError("unresolved keeper intent accepted")
    except Stop:
        pass
    try:
        names = list(entries_for(sample, mapped))
        assert len(names) == 13, names
        note = f"SDK ledger keys for all {len(names)} entries checked"
    except ImportError:
        if os.environ.get("KARATBID_REQUIRE_SDK") == "1":
            raise Stop("KARATBID_REQUIRE_SDK=1 and stellar-sdk is not installed; "
                       "the SDK ledger-key branch is mandatory in this run")
        note = "stellar-sdk not installed; ledger key shapes not checked here"
    print(f"self-test ok: WASM mapping selects all three code entries at pinned "
          f"digests, mismatched records, partial and mistyped lifetime reads, "
          f"wrong lifetime, accidental state changes and unresolved journal "
          f"intents refused; {note}")


if __name__ == "__main__":
    try:
        main()
    except Stop as e:
        print(f"stopped: {e}", file=sys.stderr)
        sys.exit(1)
