#!/usr/bin/env python3
"""Preserve and offline-verify run 3's keeper pass, separately.

  python3 scripts/verify-keeper.py             # offline, saved capture
  python3 scripts/verify-keeper.py --self-test # mutation regressions
  python3 scripts/verify-keeper.py --collect --output NEW.json
                                               # read-only, new file only

The 2026-12-16 keeper pass for the client-safety run (11 lifetime
extensions and one re-seed of the labelled mock with the same dated
reading) was first saved as a summary only,
evidence/2026-12-16/keeper-pass.json. This script is its separate
read-only collector and verifier: while public testnet history still
retained the 12 hashes, their envelopes, results, result metadata,
events and ledger headers were captured into a new file. Originals are
never overwritten and absent before-state is never backfilled; a hash
history no longer returns is named in the capture's missing list, and
the complete verifier then refuses it by that name.

What is bound, per transaction: the run and its contracts, accounts
and WASM digests, the testnet network, the summary row (label, hash,
ledger, ledger close), the recomputed transaction hash and the admin
source Ed25519 signature, one operation, consecutive source sequence
numbers, the exact ledger key in the signed footprint for an extension
(or the exact mock contract and dated arguments for the re-seed), the
successful result and fee charged in both records, the transaction's
position in its ledger against its Horizon paging token, protocol-30
headers chained across the whole pass, and the state differences in
TransactionMeta v4 decoded for the entry shapes this pass uses
(account, contract data, contract code, TTL): the TTL entry whose key
hash is the hash of the signed footprint key, its live-until before
where the metadata itself carries the earlier state and after, checked
against the summary and against run 3's later manifest lifetimes.
Current lifetimes in the capture are as of capture, named so.

Truthful limits. Public RPC and Horizon reads are not a consensus
inclusion proof. The dated mainnet source record inside the summary
was not re-read; the re-seed is bound to its stated price and original
timestamp, which does not authenticate the mock seed. Before-state
raw ledger reads were not retained in the summary, so a before value
is checked only where the metadata carries it. RPC metadata resource
counters were measured moving between reads of one journey transaction
(2026-12-16); this capture is one dated read, verified offline as
saved. No keys are read and no write is ever sent.
"""
import argparse, base64, copy, hashlib, importlib.util, json, struct, sys, time
import urllib.error
from pathlib import Path

_here = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("verify_journey",
                                               _here / "verify-journey.py")
v = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(v)

ROOT, check, Fail, is_int = v.ROOT, v.check, v.Fail, v.is_int
RUN = "client-safety"
SPEC = v.RUNS[RUN]
SUMMARY = {"file": "evidence/2026-12-16/keeper-pass.json",
           "sha256": "6bb0becd62b5a08185bb4d85d003eab2071c3cc1a77755685ecdd2c4bc363ecb"}
MANIFEST = {"file": SPEC["file"], "sha256": SPEC["sha256"]}
CAPTURE = "evidence/2026-12-16/keeper-receipts-captured-2026-12-17.json"
EXTEND_TO = 400_000
# Label, entry (None for the re-seed), hash, ledger, ledger close unix.
# Named here like the journey descriptors, and checked against the
# pinned summary re-read whole, never trusted from the capture alone.
ROWS = [
    ("keeper-ttl-karatbid-instance", "karatbid-instance",
     "5ab921cc564535ddd157523464172a81091f33314669d03f05b90723a3f57c82", 6288074, 1797464024),
    ("keeper-ttl-labelled_mock-instance", "labelled_mock-instance",
     "b94b6e3b38c705714af1739f74c874d6022e2ec309a771c8c209b03527dae8af", 6288075, 1797464029),
    ("keeper-ttl-payout_account-instance", "payout_account-instance",
     "c123ae802ce75ebe30cb16130f9ef7b0658dce6a690e84c63c3a3ef7eb233147", 6288076, 1797464034),
    ("keeper-ttl-testdollar-instance", "testdollar-instance",
     "0e35bb0ddb95907027a4b7a1fdc9ca113a4743e86951fc7aa81792489bc2c4d6", 6288077, 1797464039),
    ("keeper-ttl-labelled_mock-code", "labelled_mock-code",
     "5b8651435bbee2be3e9240e8d22fb454664de887de8035272a8f0dd7c4fc527d", 6288078, 1797464044),
    ("keeper-ttl-payout_account-code", "payout_account-code",
     "6eeaaee532056fd8d402faa2cb99d9559736356c7da0566d19379562fbeb1eda", 6288079, 1797464049),
    ("keeper-ttl-karatbid-code", "karatbid-code",
     "687af24bd280890ae27865a5a99cb93a84cc3406ee6cfa1a9ab4f57e2a684ec8", 6288080, 1797464054),
    ("keeper-ttl-lot-1", "lot-1",
     "40002194b6c13b02035207523b918afaa4d97a56410baa7d39ce25cdac116adf", 6288081, 1797464059),
    ("keeper-ttl-batch-offers-1-0", "batch-offers-1-0",
     "bc6c17cb0e606b53a8c5515e0da591ff6b644070a944949c7b9f18e111b31b36", 6288082, 1797464064),
    ("keeper-ttl-offer-1-refiner_a", "offer-1-refiner_a",
     "0c37fef840db5f785a0de637951ca13ceb9e1b694f9d32c6c81d7fc0b158fc06", 6288083, 1797464069),
    ("keeper-ttl-offer-2-refiner_b", "offer-2-refiner_b",
     "0ec47db4cfe2f11aec205d6e7075dc9f4946d46d2c2424fe113fb1bd5cea1b8e", 6288084, 1797464074),
    ("keeper-reseed-labelled-mock", None,
     "bff9c67df77244f42bcfc8e6ad78757b9788658a6ef36c9a7be2922b0dbafb25", 6288085, 1797464079),
]
MANIFEST_ENTRY = {"offer-1-refiner_a": "offer-1", "offer-2-refiner_b": "offer-2"}
GAPS = [
    "before-state raw ledger reads were not retained in keeper-pass.json; "
    "a before value is checked only where TransactionMeta v4 itself "
    "carries the earlier state, otherwise it stays summary only",
    "the dated mainnet source record in the summary was not re-read; the "
    "re-seed is bound to its stated price and original timestamp, and a "
    "labelled mock cannot authenticate its seed",
    "public RPC and Horizon reads are not a consensus inclusion proof, "
    "and current lifetimes are as of capture, not keeper time",
]
TX_KEYS = {"label", "entry", "hash", "ledger", "rpc_status", "application_order",
           "rpc_created_at_unix", "fee_bump", "horizon_successful", "created_at",
           "fee_charged", "source_account", "paging_token", "operation_count",
           "envelope_xdr", "result_xdr", "result_meta_xdr", "events"}


def expected_keys():
    """Entry -> (parsed ledger key, its exact XDR) for this run."""
    con = {n: v.contract_bytes(s) for n, s in SPEC["contracts"].items()}
    out = {}

    def data(name, contract, key, key_xdr):
        out[name] = (("contract_data", ("contract", con[contract], None), key, 1),
                     struct.pack(">ii", 6, 1) + con[contract] + key_xdr
                     + struct.pack(">i", 1))

    for name in SPEC["contracts"]:
        data(f"{name}-instance", name, ("ledger_key_contract_instance", None),
             struct.pack(">i", 20))
    for name, digest in v.WASM.items():
        out[f"{name}-code"] = (("contract_code", bytes.fromhex(digest)),
                               struct.pack(">i", 7) + bytes.fromhex(digest))
    u64 = lambda n: struct.pack(">iQ", 5, n)                # noqa: E731
    known = {
        "lot-1": ([("symbol", "Lot"), ("u64", 1)],
                  [v._enc_symbol("Lot"), u64(1)]),
        "batch-offers-1-0": ([("symbol", "BatchOffers"), ("u64", 1), ("u32", 0)],
                             [v._enc_symbol("BatchOffers"), u64(1),
                              struct.pack(">iI", 3, 0)]),
        "offer-1-refiner_a": ([("symbol", "Offer"), ("u64", 1)],
                              [v._enc_symbol("Offer"), u64(1)]),
        "offer-2-refiner_b": ([("symbol", "Offer"), ("u64", 2)],
                              [v._enc_symbol("Offer"), u64(2)]),
    }
    for name, (parts, xdrs) in known.items():
        data(name, "karatbid", ("vec", parts), v._enc_vec(xdrs))
    for name, contract in (("testdollar-balance-payout", "payout_account"),
                           ("testdollar-balance-karatbid", "karatbid")):
        addr = ("address", ("contract", con[contract], None))
        data(name, "testdollar", ("vec", [("symbol", "Balance"), addr]),
             v._enc_vec([v._enc_symbol("Balance"),
                         struct.pack(">ii", 18, 1) + con[contract]]))
    return out


# --------------------------------------- TransactionMeta v4, keeper shapes
def _contract_event(x):
    check(x.i32() == 0, "unknown contract event extension")
    contract = x.take(32) if x.boolean() else None
    kind = x.i32()
    check(x.i32() == 0, "unknown contract event body")
    return {"contract": contract, "type": kind, "topics": x.vec(v.scval),
            "data": v.scval(x)}


def _account_entry(x):
    out = {"account": v._account_id(x), "balance": x.i64(), "seq": x.i64(),
           "num_sub_entries": x.u32(), "inflation": x.opt(v._account_id),
           "flags": x.u32(), "home_domain": x.string(32),
           "thresholds": x.take(4),
           "signers": x.vec(lambda x: (v._signer_key(x), x.u32()), 20)}
    ext = x.i32()
    if ext == 1:
        out["liabilities"] = (x.i64(), x.i64())
        ext = x.i32()
        if ext == 2:
            out["num_sponsored"], out["num_sponsoring"] = x.u32(), x.u32()
            out["signer_sponsoring"] = x.vec(lambda x: x.opt(v._account_id), 20)
            ext = x.i32()
            if ext == 3:
                check(x.i32() == 0, "unknown account extension v3 point")
                out["seq_ledger"], out["seq_time"] = x.u32(), x.u64()
                ext = 0
        check(ext == 0, "unknown account entry extension")
    else:
        check(ext == 0, "unknown account entry extension")
    return ("account", out)


def _ledger_entry(x):
    modified = x.u32()
    t = x.i32()
    if t == 0:
        data = _account_entry(x)
    elif t == 6:
        check(x.i32() == 0, "unknown contract data extension")
        data = ("contract_data", {"contract": v._scaddr(x), "key": v.scval(x),
                                  "durability": x.i32(), "val": v.scval(x)})
    elif t == 7:
        ext = x.i32()
        if ext == 1:
            check(x.i32() == 0, "unknown contract code v1 point")
            check(x.i32() == 0, "unknown contract code cost point")
            costs = [x.u32() for _ in range(10)]
        else:
            check(ext == 0, "unknown contract code extension")
            costs = None
        data = ("contract_code", {"hash": x.take(32), "code": x.opaque(),
                                  "cost_inputs": costs})
    elif t == 9:
        data = ("ttl", {"key_hash": x.take(32), "live_until": x.u32()})
    else:
        raise Fail(f"ledger entry type {t} is outside the keeper metadata schema")
    ext = x.i32()
    if ext == 1:
        x.opt(v._account_id)                     # sponsoring id
        check(x.i32() == 0, "unknown ledger entry v1 extension")
    else:
        check(ext == 0, "unknown ledger entry extension")
    return {"last_modified": modified, "data": data}


def _changes(x):
    names = {0: "created", 1: "updated", 2: "removed", 3: "state", 4: "restored"}

    def one(x):
        t = x.i32()
        check(t in names, f"unknown ledger entry change {t}")
        return (names[t], v._ledger_key(x) if t == 2 else _ledger_entry(x))
    return x.vec(one)


def parse_meta_v4(b):
    x = v.Xdr(b)
    check(x.i32() == 4, "result metadata is not version 4")
    check(x.i32() == 0, "unknown transaction metadata extension")
    before = _changes(x)

    def operation(x):
        check(x.i32() == 0, "unknown operation metadata extension")
        return {"changes": _changes(x), "events": x.vec(_contract_event)}
    operations = x.vec(operation)
    after = _changes(x)

    def soroban(x):
        ext = x.i32()
        fees = None
        if ext == 1:
            check(x.i32() == 0, "unknown Soroban metadata v1 point")
            fees = (x.i64(), x.i64(), x.i64())
        else:
            check(ext == 0, "unknown Soroban metadata extension")
        return {"fee_components": fees, "return": x.opt(v.scval)}
    meta = {"before": before, "operations": operations, "after": after,
            "soroban": x.opt(soroban),
            "events": x.vec(lambda x: (x.i32(), _contract_event(x))),
            "diagnostic": x.vec(lambda x: (x.boolean(), _contract_event(x)))}
    x.done("transaction metadata v4")
    return meta


def bind_extension_key(label, env, expected):
    check(env["soroban"] is not None
          and env["soroban"]["read_only"] == [expected]
          and env["soroban"]["read_write"] == [],
          f"{label} signed footprint is not exactly its named ledger key")


def _pinned(record, what):
    raw = (ROOT / record["file"]).read_bytes()
    check(hashlib.sha256(raw).hexdigest() == record["sha256"],
          f"{what} digest moved")
    return v.load_strict_json(raw)


def verify(c):
    check(isinstance(c, dict), "keeper capture is not an object")
    v.strict_value_types(c, (("transactions", "*", "horizon_successful"),
                             ("transactions", "*", "fee_bump")))
    check(set(c) == {"what", "run", "network_passphrase", "rpc", "horizon",
                     "captured_at_utc", "source_summary", "journey_manifest",
                     "contracts", "accounts", "wasm", "dated_price",
                     "transactions", "ledger_headers",
                     "lifetimes_at_capture", "missing", "named_gaps"},
          "keeper capture keys moved")
    check(c["run"] == RUN and c["network_passphrase"] == v.PASSPHRASE
          and c["rpc"] == v.RPC and c["horizon"] == v.HORIZON
          and c["contracts"] == SPEC["contracts"]
          and c["accounts"] == SPEC["accounts"] and c["wasm"] == v.WASM
          and c["source_summary"] == SUMMARY
          and c["journey_manifest"] == MANIFEST and c["named_gaps"] == GAPS,
          "keeper capture names another run, network or source")
    captured_s = v.iso_s(c["captured_at_utc"])
    summary, manifest = _pinned(SUMMARY, "keeper summary"), \
        _pinned(MANIFEST, "run 3 manifest")
    price_raw, price_ts = SPEC["price_raw"], SPEC["price_ts"]
    check(c["dated_price"] == {"price_raw_8dp_usd_per_xaum_token": price_raw,
                               "timestamp": price_ts}
          and summary["source_record"]["price_raw"] == price_raw
          and summary["source_record"]["price_timestamp"] == price_ts
          and summary["ledgers"] == EXTEND_TO
          and summary["extended"] == [r[1] for r in ROWS if r[1]],
          "dated price or extension set disagrees with the summary")
    check({label: {"hash": h, "ledger": led, "ledger_close_unix": close}
           for label, _, h, led, close in ROWS} == summary["transactions"],
          "named rows disagree with the pinned summary")
    journey_hashes = {r[1] for spec in v.RUNS.values() for r in spec["rows"]}
    check(not journey_hashes & {r[2] for r in ROWS}
          and len({r[2] for r in ROWS}) == 12,
          "keeper hashes overlap a journey or each other")
    check(c["missing"] == [],
          f"keeper capture is incomplete, missing: {c['missing']}")
    rows = c["transactions"]
    check([(t.get("label"), t.get("entry"), t.get("hash"), t.get("ledger"))
           for t in rows] == [(a, b, h, led) for a, b, h, led, _ in ROWS],
          "keeper transaction set, order or ledgers moved")
    check(captured_s >= max(r[4] for r in ROWS),
          "capture time predates the keeper pass")

    headers = {}
    check(set(c["ledger_headers"]) == {str(r[3]) for r in ROWS},
          "keeper header set moved")
    for _, _, _, led, close in ROWS:
        h = c["ledger_headers"][str(led)]
        check(set(h) == {"header_xdr", "closed_at", "protocol_version"},
              f"header {led} keys moved")
        parsed = v.parse_header(v.strict_b64(h["header_xdr"], f"header {led}"))
        check(parsed["sequence"] == led and parsed["protocol"] == 30
              and is_int(h["protocol_version"]) and h["protocol_version"] == 30
              and parsed["close_s"] == close == v.iso_s(h["closed_at"])
              and parsed["close_ms"] is not None, f"header {led}")
        headers[led] = parsed
    for led in sorted(headers)[:-1]:
        check(led + 1 in headers
              and headers[led + 1]["previous"] == headers[led]["hash"],
              f"header {led + 1} does not chain to {led}")

    keys = expected_keys()
    admin = v.account_bytes(SPEC["accounts"]["admin"])
    sequences, fees, facts = [], 0, []
    for t, (label, entry, digest_hex, led, close) in zip(rows, ROWS):
        check(set(t) == TX_KEYS and t["rpc_status"] == "SUCCESS"
              and t["horizon_successful"] is True and t["fee_bump"] is False
              and is_int(t["ledger"]) and is_int(t["fee_charged"])
              and t["fee_charged"] > 0 and is_int(t["application_order"])
              and t["rpc_created_at_unix"] == close
              and t["created_at"] == c["ledger_headers"][str(led)]["closed_at"]
              and t["source_account"] == SPEC["accounts"]["admin"]
              and t["operation_count"] == 1 and is_int(t["operation_count"])
              and t["paging_token"]
              == str((led << 32) | (t["application_order"] << 12)),
              f"{label} record, time, source or derived paging token")
        env = v.parse_envelope(v.strict_b64(t["envelope_xdr"], f"{label} envelope"))
        digest = hashlib.sha256(v.NETWORK_ID + struct.pack(">i", 2)
                                + env["raw"]).digest()
        check(digest.hex() == digest_hex
              and env["source"] == ("account", admin, None)
              and any(hint == admin[-4:] and v.ed_verify(admin, digest, sig)
                      for hint, sig in env["sigs"])
              and len(env["ops"]) == 1 and env["ops"][0]["source"] is None
              and env["fee"] >= t["fee_charged"],
              f"{label} envelope hash, admin signature or fee")
        sequences.append(env["seq"])
        result = v.parse_result(v.strict_b64(t["result_xdr"], f"{label} result"))
        check(result["fee_charged"] == t["fee_charged"]
              and [r[0] for r in result["results"]] == [env["ops"][0]["type"]],
              f"{label} result or fee")
        fees += t["fee_charged"]
        meta_bytes = v.strict_b64(t["result_meta_xdr"], f"{label} metadata")
        meta = parse_meta_v4(meta_bytes)
        check(len(meta["operations"]) == 1, f"{label} metadata operations")
        events = t["events"]
        check(isinstance(events, dict)
              and set(events) == {"transactionEventsXdr", "contractEventsXdr"},
              f"{label} events shape")
        for s in events["transactionEventsXdr"] or []:
            b = v.strict_b64(s, f"{label} transaction event")
            v.parse_transaction_event(b)
            check(b in meta_bytes, f"{label} transaction event not in metadata")
        groups = events["contractEventsXdr"] or []
        check(len(groups) == 1, f"{label} contract event groups")
        for s in groups[0]:
            b = v.strict_b64(s, f"{label} contract event")
            v.parse_contract_event(b)
            check(b in meta_bytes, f"{label} contract event not in metadata")
        changes = ([("before",) + x for x in meta["before"]]
                   + [("operation",) + x for x in meta["operations"][0]["changes"]]
                   + [("after",) + x for x in meta["after"]])
        for _, _, e in changes:
            if isinstance(e, dict) and e["data"][0] == "account":
                check(e["data"][1]["account"] == admin,
                      f"{label} metadata touches another account")
        check(meta["soroban"] is not None
              and meta["soroban"]["fee_components"] is not None
              and all(n >= 0 for n in meta["soroban"]["fee_components"])
              and meta["soroban"]["fee_components"][2]
              <= meta["soroban"]["fee_components"][1]
              and sum(meta["soroban"]["fee_components"][:2]) <= t["fee_charged"],
              f"{label} metadata fee components")
        check(groups == [[]], f"{label} contract events are not empty")
        if entry is not None:
            check(env["ops"][0]["type"] == 25
                  and env["ops"][0]["body"] == ("extend_footprint_ttl", EXTEND_TO),
                  f"{label} is not an extension to {EXTEND_TO}")
            expected, key_xdr = keys[entry]
            bind_extension_key(label, env, expected)
            ttls = [(phase, kind, e) for phase, kind, e in changes
                    if isinstance(e, dict) and e["data"][0] == "ttl"]
            check(ttls and all(e["data"][1]["key_hash"]
                               == hashlib.sha256(key_xdr).digest()
                               for _, _, e in ttls),
                  f"{label} metadata TTL is not the signed key")
            after = [e["data"][1]["live_until"] for _, kind, e in ttls
                     if kind in ("updated", "created", "restored")]
            before = [e["data"][1]["live_until"] for _, kind, e in ttls
                      if kind == "state"]
            want = led + EXTEND_TO
            check(after == [want]
                  and summary["lifetimes_after"]["entries"][entry] == want
                  and manifest["storage_lifetimes_at_collection"]["entries"]
                      [MANIFEST_ENTRY.get(entry, entry)]["live_until_ledger"] == want,
                  f"{label} live-until after is not ledger plus {EXTEND_TO}")
            check(before == [summary["lifetimes_before"]["entries"][entry]],
                  f"{label} metadata before-state disagrees with the summary")
            facts.append({"label": label, "entry": entry, "ledger": led,
                          "live_until": want, "before_in_metadata": before,
                          "fee_charged": t["fee_charged"]})
        else:
            body = env["ops"][0]["body"]
            mock = ("contract", v.contract_bytes(SPEC["contracts"]["labelled_mock"]),
                    None)
            check(env["ops"][0]["type"] == 24 and body[0] == "invoke_host"
                  and body[1][0] == "invoke"
                  and body[1][1]["contract"] == mock
                  and body[1][1]["fn"] == "set_price"
                  and body[1][1]["args"] == [("i128", price_raw),
                                              ("u64", price_ts)]
                  and [e["cred"] for e in body[2]] == [("source",)]
                  and env["soroban"]["read_only"] == [keys["labelled_mock-code"][0]]
                  and env["soroban"]["read_write"]
                  == [keys["labelled_mock-instance"][0]],
                  "re-seed is not the exact mock, dated price and footprint")
            written = [e for _, kind, e in changes
                       if isinstance(e, dict) and e["data"][0] == "contract_data"
                       and kind in ("updated", "created")]
            earlier = [e for _, kind, e in changes
                       if isinstance(e, dict) and e["data"][0] == "contract_data"
                       and kind == "state"]
            want_val = ("instance", (
                ("wasm", bytes.fromhex(v.WASM["labelled_mock"])),
                [(("vec", [("symbol", "Admin")]),
                  ("address", ("account", admin, None))),
                 (("vec", [("symbol", "Price")]),
                  ("map", [(("symbol", "price"), ("i128", price_raw)),
                           (("symbol", "timestamp"), ("u64", price_ts))])),
                 (("vec", [("symbol", "ReferenceToken")]),
                  ("address", ("contract",
                               v.contract_bytes(v.REFERENCE_TOKEN), None)))]))
            seeded = int([r[2] for r in SPEC["rows"]
                          if r[0] == "mock-set-price"][0])
            check(len(written) == 1 and len(earlier) == 1
                  and written[0]["last_modified"] == led
                  and earlier[0]["last_modified"] == seeded
                  and written[0]["data"][1]["contract"] == mock
                  and written[0]["data"][1]["key"]
                  == ("ledger_key_contract_instance", None)
                  and written[0]["data"][1]["val"] == want_val
                  and earlier[0]["data"] == written[0]["data"],
                  "re-seed metadata is not the same dated mock instance, "
                  "before and after")
            facts.append({"label": label, "entry": None, "ledger": led,
                          "price_raw": price_raw, "price_timestamp": price_ts,
                          "fee_charged": t["fee_charged"],
                          "mock_instance": written[0]["data"][1]["val"]})
    check(sequences == list(range(sequences[0], sequences[0] + 12)),
          "keeper source sequence numbers are not consecutive")

    current = c["lifetimes_at_capture"]
    check(set(current) == {"latest_ledger", "entries"}
          and is_int(current["latest_ledger"])
          and current["latest_ledger"] >= ROWS[-1][3]
          and set(current["entries"]) == set(keys),
          "lifetimes at capture shape")
    for name, e in current["entries"].items():
        want = summary["lifetimes_after"]["entries"].get(name)
        if want is None:
            check(e is None, f"{name} was absent and is not invented at capture")
        else:
            check(isinstance(e, dict)
                  and set(e) == {"live_until_ledger", "last_modified_ledger"}
                  and is_int(e["live_until_ledger"])
                  and is_int(e["last_modified_ledger"])
                  and e["live_until_ledger"] == want
                  and e["last_modified_ledger"] <= current["latest_ledger"]
                  < e["live_until_ledger"],
                  f"{name} lifetime at capture")
    return {"facts": facts, "total_fee": fees, "captured_at_utc": c["captured_at_utc"],
            "latest_ledger": current["latest_ledger"]}


# ------------------------------------------------------- read-only collection
def _retry(fn, *args):
    last = None
    for i in range(6):
        try:
            return fn(*args)
        except urllib.error.HTTPError:
            raise
        except Exception as e:                   # transient read drop
            last = e
            time.sleep(2 + 2 * i)
    raise last


def collect():
    txs, headers, missing = [], {}, []
    for label, entry, digest, led, _ in ROWS:
        got = _retry(v.rpc, "getTransaction", {"hash": digest})
        if got.get("status") == "NOT_FOUND":
            missing.append(f"{label}:rpc_transaction")
            continue
        try:
            hz = _retry(v.get, f"{v.HORIZON}/transactions/{digest}")
        except urllib.error.HTTPError as e:
            check(e.code == 404, f"{label} Horizon read failed {e.code}")
            missing.append(f"{label}:horizon")
            continue
        check(got.get("txHash") == digest and got["ledger"] == led
              and hz["hash"] == digest and hz["ledger"] == led,
              f"{label} live identity moved")
        txs.append({"label": label, "entry": entry, "hash": digest,
                    "ledger": got["ledger"], "rpc_status": got["status"],
                    "application_order": got.get("applicationOrder"),
                    "rpc_created_at_unix": v.read_int(got.get("createdAt"),
                                                      "RPC createdAt"),
                    "fee_bump": got.get("feeBump"),
                    "horizon_successful": hz["successful"],
                    "created_at": hz["created_at"],
                    "fee_charged": v.read_int(hz["fee_charged"], "fee"),
                    "source_account": hz["source_account"],
                    "paging_token": hz["paging_token"],
                    "operation_count": hz["operation_count"],
                    "envelope_xdr": got.get("envelopeXdr"),
                    "result_xdr": got.get("resultXdr"),
                    "result_meta_xdr": got.get("resultMetaXdr"),
                    "events": got.get("events")})
        if str(led) not in headers:
            h = _retry(v.get, f"{v.HORIZON}/ledgers/{led}")
            headers[str(led)] = {"header_xdr": h["header_xdr"],
                                 "closed_at": h["closed_at"],
                                 "protocol_version": h["protocol_version"]}
    keys = expected_keys()
    labels = list(keys)
    # One key per read: a code entry carries its whole WASM, and one
    # dropped read should cost one retry, not the whole capture.
    found, latest = {}, 0
    for name in labels:
        xdr = base64.b64encode(keys[name][1]).decode()
        got = _retry(v.rpc, "getLedgerEntries", {"keys": [xdr]})
        latest = max(latest, got["latestLedger"])
        for e in got.get("entries") or []:
            check(e["key"] == xdr, f"{name} ledger entry key moved")
            found[name] = {"live_until_ledger": e.get("liveUntilLedgerSeq"),
                           "last_modified_ledger": e.get("lastModifiedLedgerSeq")}
    return {
        "what": "Public read-only receipts for run 3's 2026-12-16 keeper "
                "pass, captured separately while testnet history retained "
                "them: 11 lifetime extensions and one re-seed of the "
                "labelled mock with the same dated reading. The summary "
                "in keeper-pass.json is unchanged; nothing absent was "
                "backfilled, and lifetimes here are as of capture.",
        "run": RUN, "network_passphrase": v.PASSPHRASE, "rpc": v.RPC,
        "horizon": v.HORIZON,
        "captured_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source_summary": SUMMARY, "journey_manifest": MANIFEST,
        "contracts": SPEC["contracts"], "accounts": SPEC["accounts"],
        "wasm": v.WASM,
        "dated_price": {"price_raw_8dp_usd_per_xaum_token": SPEC["price_raw"],
                        "timestamp": SPEC["price_ts"]},
        "transactions": txs, "ledger_headers": headers,
        "lifetimes_at_capture": {"latest_ledger": latest,
                                 "entries": {n: found.get(n) for n in labels}},
        "missing": missing, "named_gaps": GAPS,
    }


def self_test(c):
    facts = verify(c)
    try:
        v.load_strict_json('{"a": 1, "a": 2}')
    except Fail:
        pass
    else:
        raise Fail("duplicate JSON key accepted")
    # Wrong key, at the binding itself: offer 2's footprint is not
    # offer 1's key, whatever a row label says.
    keys = expected_keys()
    offer2 = [t for t in c["transactions"] if t["entry"] == "offer-2-refiner_b"][0]
    env = v.parse_envelope(v.strict_b64(offer2["envelope_xdr"], "offer 2"))
    try:
        bind_extension_key("offer-1", env, keys["offer-1-refiner_a"][0])
    except Fail:
        pass
    else:
        raise Fail("wrong ledger key accepted")
    mutations = {}

    def add(name, fn):
        d = copy.deepcopy(c)
        fn(d)
        mutations[name] = d
    add("crossed run name", lambda d: d.__setitem__("run", "client"))
    add("crossed run contracts",
        lambda d: d.__setitem__("contracts", v.RUNS["client"]["contracts"]))
    add("wrong entry on an extension",
        lambda d: d["transactions"][9].__setitem__("entry", "offer-2-refiner_b"))
    add("changed price timestamp",
        lambda d: d["dated_price"].__setitem__(
            "timestamp", d["dated_price"]["timestamp"] + 1))
    add("changed price",
        lambda d: d["dated_price"].__setitem__(
            "price_raw_8dp_usd_per_xaum_token",
            d["dated_price"]["price_raw_8dp_usd_per_xaum_token"] + 1))
    add("missing receipt", lambda d: d["transactions"].pop())
    add("missing receipt named but incomplete",
        lambda d: (d["transactions"].pop(),
                   d.__setitem__("missing", ["keeper-reseed-labelled-mock:rpc_transaction"])))
    add("short lifetime at capture",
        lambda d: d["lifetimes_at_capture"]["entries"]["lot-1"]
        .__setitem__("live_until_ledger",
                     d["lifetimes_at_capture"]["latest_ledger"] + 1))
    add("2001 capture date",
        lambda d: d.__setitem__("captured_at_utc", "2001-01-01T00:00:00Z"))
    add("arbitrary paging token",
        lambda d: d["transactions"][0].__setitem__("paging_token", "1"))
    add("boolean fee",
        lambda d: d["transactions"][0].__setitem__("fee_charged", True))
    add("fee raised",
        lambda d: d["transactions"][0].__setitem__(
            "fee_charged", d["transactions"][0]["fee_charged"] + 1))
    add("summary digest moved",
        lambda d: d["source_summary"].__setitem__("sha256", "0" * 64))
    add("absent balance invented",
        lambda d: d["lifetimes_at_capture"]["entries"].__setitem__(
            "testdollar-balance-karatbid",
            {"live_until_ledger": 9999999, "last_modified_ledger": 6288085}))
    refused = []
    for label, changed in mutations.items():
        try:
            verify(changed)
        except (Fail, KeyError, TypeError, IndexError, ValueError) as e:
            refused.append(f"{label} ({e})" if str(e) else label)
            continue
        raise Fail(f"keeper mutation accepted: {label}")
    print(f"keeper: self-test ok, unmutated capture accepted and "
          f"{len(refused)} mutations refused, duplicate JSON keys and a "
          f"wrong ledger key refused at the binding")
    for r in refused:
        print(f"  refused: {r}")
    return facts


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--collect", action="store_true",
                    help="read-only collection to a new file")
    ap.add_argument("--output", help="collection destination; must not exist")
    ap.add_argument("--file", default=CAPTURE, help="saved capture to verify")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.collect:
        out = Path(args.output) if args.output else ROOT / CAPTURE
        check(not out.exists(),
              f"{out} already exists; collection never overwrites a receipt")
        capture = collect()
        if not capture["missing"]:
            verify(capture)                      # validate before preserving
        text = json.dumps(capture, indent=1) + "\n"
        if not capture["missing"]:
            verify(v.load_strict_json(text))
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("x") as f:
            f.write(text)
        print(f"collected {out} ({out.stat().st_size} bytes) "
              f"sha256={hashlib.sha256(text.encode()).hexdigest()} "
              f"missing={capture['missing'] or 'none'}")
        return
    path = ROOT / args.file if not Path(args.file).is_absolute() else Path(args.file)
    check(path.exists(), f"keeper capture is missing at {args.file}")
    raw = path.read_bytes()
    c = v.load_strict_json(raw)
    if args.self_test:
        self_test(c)
        return
    facts = verify(c)
    ext = [f for f in facts["facts"] if f["entry"]]
    print(f"[keeper] saved capture: {args.file} "
          f"sha256={hashlib.sha256(raw).hexdigest()} captured "
          f"{facts['captured_at_utc']}, run {RUN}, 12 transactions, "
          f"missing none")
    print(f"[keeper] signed intent: 12 envelopes decoded strictly, hashes "
          f"recomputed, admin signatures verified, consecutive sequences, "
          f"11 exact footprint keys extended to {EXTEND_TO}, one mock "
          f"re-seed at the original dated timestamp")
    print(f"[keeper] observed outcomes: results and fees (total "
          f"{facts['total_fee']} testnet stroops), protocol-30 headers "
          f"chained 6288074-6288085, metadata v4 TTL state differences "
          f"for {len(ext)} entries (live-until ledger plus {EXTEND_TO}, "
          f"before-state in metadata for "
          f"{sum(bool(f['before_in_metadata']) for f in ext)}), mock "
          f"instance written once, lifetimes at capture ledger "
          f"{facts['latest_ledger']}")
    print("[keeper] live re-check: not run (offline); the capture is one "
          "dated public read, not a consensus proof")


if __name__ == "__main__":
    try:
        main()
    except Fail as e:
        print(f"verification failed: {e}", file=sys.stderr)
        sys.exit(1)
