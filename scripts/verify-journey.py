#!/usr/bin/env python3
"""Preserve and offline-verify the 2026-12-16 KaratBid testnet journey.

  python3 scripts/verify-journey.py            # offline, stdlib only
  python3 scripts/verify-journey.py --collect  # read-only RPC/Horizon/CLI
                                               # reads; needs stellar CLI
                                               # and client/requirements.txt

The manifest (evidence/2026-12-16/manifest.json) holds only public chain
data: every transaction's envelope, result and metadata XDR, Horizon
fee and ledger header, the settlement transfer event, effects, contract
reads, balances and storage lifetimes, each dated. No keys, no private
logs. Offline verification rejects a substituted hash, a missing row, a
wrong network, amount, payout id or ledger sequence, and recomputes the
arithmetic. It does not authenticate the network itself: anyone can
re-run --collect against testnet while the records are retained and
compare, and current availability is reported separately from history.
"""
import argparse, base64, json, struct, subprocess, sys, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "evidence/2026-12-16/manifest.json"
PASSPHRASE = "Test SDF Network ; September 2015"
RPC = "https://soroban-testnet.stellar.org"
HORIZON = "https://horizon-testnet.stellar.org"
CONTRACTS = {
    "karatbid": "CB2UDVFQBCGRDZFCM2MRYEGOHLRGEYQYRD6BVBON46X4MLIFUYR2AB2U",
    "labelled_mock": "CDTF3I5MR4OJ2G5NS3SNNP245BQ2GAA3R3T34HH6B7L2A2WWPEO7DGBQ",
    "payout_account": "CBQQZ6VZZTMEXMFKZR2YUYBJRZ6I275455YTAMZPWDYZW462JODZMGOP",
    "testdollar": "CBETAZYU7KZNN5IPOYSL3XUSVRZJBWUG2MMFQT7OEV6ZJLUHQF7NQBBY",
}
ACCOUNTS = {
    "admin": "GCRCDY6IN6M2KFCBSQ5ZKWHN3HEPB4O32XXAX27RGETXP3QAYVEFMK26",
    "seller": "GC3MEKNPCSB5LGAUTIE4WHCGWYTFBFDJCHE5WJE5VQEPUYDFQFTTQ4QP",
    "refiner_a": "GDYURIZVM5F3XL4DPQIWDUBXOFII4QIDY3NOXUCFXA4SU5AGFYGSR55Z",
    "refiner_b": "GCIC57YRDWHIQ5MELU2LMPMETYIVXED6JXFPKL32SE22UNPAY65KPLYU",
}
WASM = {
    "karatbid": "9351e4b05307d1d57e187a0fed8cfa3df00c9fe88870f0df662993a07044462a",
    "labelled_mock": "272b115c110f70abfed70b1f2b994b8386dd89f27663b04c56dfcfa259e8a65f",
    "payout_account": "4944d0e6b39a97d6ddbbbfc4484026509e8d6688b55ff117b319d015c6a28fd5",
}
EXPECTED = [['friendbot-admin', '65e8fe3cb3c549e31e78265a4cf4ace4f3f194b5d0e47f5b3cf11abc3eb52dbd', '6286228'], ['friendbot-seller', '98c909a8cd3befac47cbaab756acdff5b4ef118c317f6b53cf93b333e138a464', '6286229'], ['friendbot-refiner-a', 'de779dc3760130875eabe1d7bf1aa42721779bb6e18a53e946dc9843d90d7619', '6286230'], ['friendbot-refiner-b', '7e35a91858f510152499ea9ea9fec88e283b8b49c36293376cb8b6f06064e5b9', '6286231'], ['mock-wasm-upload', 'fbaec40ddd9b68a7dec9bd42848290699a758b6deb2dd18bc7d1ba6e7e8134b7', '6286235'], ['mock-deploy', '8db1e71b3e8a0a5b3239563102cb3e7a2d94046836ae211e8243a37ffe560369', '6286236'], ['testdollar-sac-deploy', 'fb40947e8e4a2d74ff545bbecdc86d1f94da7ed6fe660490ed8b307d9089ae99', '6286239'], ['payout-wasm-upload', 'ac81451b38588955a2d04e43d9a28c73e95ab45f390320cc2f8175db2e4bfffd', '6286241'], ['payout-deploy', 'e335cbad151340d4eeb97e25cf5b0ef9a15f8c408f49085e7a4e837fef628c1d', '6286242'], ['karatbid-wasm-upload', 'ce569bc835b547edebaad523d76e10801a05bb7f7167eb57bebe742c55f1ff01', '6286243'], ['karatbid-deploy', '44b1de9d150da496f7c581ca1a10bc8557db9d4b617c835eb159bde391b62204', '6286244'], ['mock-init', 'e9a39df4012c1c66ee37a616020c5de470dd8e7cf19e84a13bfee2f977e91506', '6286248'], ['mock-set-price', 'e9320aaedd6d22c576e8cded0808290b39a063833426e695e2d1fdf00fcc269d', '6286249'], ['payout-init', 'c90860526f6ba453fd7b345414e8f0ca3f6456be577f2b2c284bd18021ac2b2a', '6286250'], ['karatbid-init', '9664ce9058df7d6c059d8666b9b27810d6628231617b88aac288f44c336df98b', '6286252'], ['trust-seller', 'e9f6654facb1549382b40b3c89ed8c423e44fab225fc88b9e009d81681de917f', '6286255'], ['trust-refiner-a', 'a897ed81d614f60e1fb33fc8fe8269cb0a6d5b6b95c706e4b2b11a3167f5d060', '6286256'], ['trust-refiner-b', '457b9af0f91cccd754753a4e261f44f147074a6beeb0f460ad110067189ba943', '6286257'], ['create-lot-w', '67e20650bf56f74bf3019e666ef518c33ff16d8bf1b23e289255a79e0d1986b2', '6286260'], ['offer-a', '31ef3a9d46a8a52bc32bfb5ce76c29fdcb9b44ebea93e59833c1674a2958cc9a', '6286264'], ['offer-b', '3a2570a2e507616a00a48c38843174028f1acb91d498808bd5a349724971c2c0', '6286266'], ['mint-testdollar-b', '5292bd00816ca0712bc4476d58204a8b73a3666d378fb86f9576138415fc9d21', '6286269'], ['accept', 'e9baadfaaf5acf96ee42efde0ccc4c2866abd8616fa6dceaa2495ab7a5c84ced', '6286270'], ['settle', 'f646b05883c4cdd63322e0c65eb7f27e23ae83d59dd85cad70202f7d0e40e096', '6286291'], ['withdraw', 'a1e5f255b7cb4de457ce52bc7d6233c010a054fdeee30126e848417e6e84e56f', '6286296'], ['propose-upgrade-ml-dsa', 'fc0b0237973261394206c45b6d9bef210d1f76c6e1f06267ab381a489d6793c8', '6286300'], ['cancel-upgrade', 'fef0f15abc3aa9e6c90a113d512f5c6e86bbe662ec408728c711bfe91be39c37', '6286302']]
PRICE_RAW, PRICE_TS = 367_369_500_000, 1_797_451_430
REFERENCE, NET_A, NET_B = 88_584_027_686, 79_154_826_301, 80_997_305_471


def check(cond, message):
    if not cond:
        raise SystemExit(f"verification failed: {message}")


# --- minimal SCVal map reader (transfer event data), no assertions ---
class Xdr:
    def __init__(self, b): self.b, self.i = b, 0
    def take(self, n):
        v = self.b[self.i:self.i + n]
        check(len(v) == n, "truncated XDR")
        self.i += n
        return v
    def u32(self): return struct.unpack(">I", self.take(4))[0]
    def i32(self): return struct.unpack(">i", self.take(4))[0]
    def u64(self): return struct.unpack(">Q", self.take(8))[0]
    def i64(self): return struct.unpack(">q", self.take(8))[0]
    def opaque(self):
        n = self.u32(); v = self.take(n); self.take(-n % 4); return v


def scval(x):
    t = x.i32()
    if t == 5: return x.u64()
    if t == 3: return x.u32()
    if t == 10: return (x.i64() << 64) | x.u64()          # i128
    if t in (13, 14, 15): return x.opaque().decode("utf-8", "replace")
    if t == 17:                                            # map
        check(x.u32() == 1, "empty event map")
        return {scval(x): scval(x) for _ in range(x.u32())}
    if t == 16:
        check(x.u32() == 1, "empty vec")
        return [scval(x) for _ in range(x.u32())]
    if t == 1: return None
    raise SystemExit(f"verification failed: SCVal type {t} not expected in event data")


def verify(m):
    check(m["network_passphrase"] == PASSPHRASE, "wrong network")
    check(m["contracts"] == CONTRACTS and m["accounts"] == ACCOUNTS, "identities moved")
    check(m["wasm"] == WASM, "WASM hashes moved")
    rows = [(t["label"], t["hash"], str(t["ledger"])) for t in m["transactions"]]
    check(rows == [tuple(r) for r in EXPECTED], "transaction set, order or ledgers moved")
    check(len({t["hash"] for t in m["transactions"]}) == 27, "hashes not unique")
    for t in m["transactions"]:
        check(t["rpc_status"] == "SUCCESS" and t["horizon_successful"] is True,
              f"{t['label']} not successful in both records")
        check(bool(t["envelope_xdr"]) and bool(t["result_xdr"]), f"{t['label']} XDR missing")
        check(str(t["ledger"]) in m["ledger_headers"], f"{t['label']} header missing")
    check(PRICE_RAW * 100_000 * 18 * 10_000 // (24 * 311_034_768 * 10) == REFERENCE,
          "reference arithmetic")
    check(REFERENCE * 9500 // 10_000 - 5_000_000_000 == NET_A, "net A")
    check(REFERENCE * 9200 // 10_000 - 500_000_000 == NET_B, "net B")
    reads = m["reads"]
    lot = reads["get_lot_1"]
    check(int(lot["batches"][0]["reference"]) == REFERENCE, "lot reference")
    check(lot["payout"] == CONTRACTS["payout_account"] and lot["payout_id"] == 1,
          "lot payout or id")
    check(int(lot["snapshot_price_raw"]) == PRICE_RAW and lot["snapshot_timestamp"] == PRICE_TS,
          "snapshot")
    check(int(reads["get_offer_1"]["net"]) == NET_A, "offer 1 net")
    check(int(reads["get_offer_2"]["net"]) == NET_B, "offer 2 net")
    check(reads["best_offer_after_sale"] == 0, "a sold batch has no winner")
    check(reads["mock_is_mock"] is True, "mock label")
    events = [e for e in m["settle_events"] if e["contractId"] == CONTRACTS["testdollar"]]
    check(bool(events), "settlement transfer event missing (recorded only would be named)")
    data = scval(Xdr(base64.b64decode(events[0]["value"])))
    check(data.get("to_muxed_id") == 1, f"to_muxed_id {data.get('to_muxed_id')}")
    check(data.get("amount") == NET_B, f"transfer amount {data.get('amount')}")
    check(m["balances_at_collection"]["seller"] == NET_B, "seller balance at collection")
    check(m["balances_at_collection"]["karatbid"] == 0, "KaratBid held funds")
    fees = [t["fee_charged"] for t in m["transactions"] if t.get("fee_charged") is not None]
    print(f"offline verification ok: 27 transactions, headers, W event "
          f"to_muxed_id=1 amount={NET_B}, arithmetic, {len(fees)} Horizon fees, "
          f"collected {m['collected_at_utc']}")


def rpc(method, params=None):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                       "params": params or {}}).encode()
    req = urllib.request.Request(RPC, body, {"Content-Type": "application/json", "User-Agent": "karatbid-verify-journey/1"})
    with urllib.request.urlopen(req, timeout=60) as r:
        out = json.load(r)
    check("result" in out, f"RPC {method}: {out.get('error')}")
    return out["result"]


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "karatbid-verify-journey/1"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def cli_read(contract, fn, *args):
    cmd = ["stellar", "contract", "invoke", "--id", contract, "--rpc-url", RPC,
           "--network-passphrase", PASSPHRASE, "--source-account", ACCOUNTS["admin"],
           "--send=no", "--", fn, *args]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        return {"unavailable": r.stderr.strip()[-300:]}
    text = r.stdout.strip()
    return json.loads(text) if text else None


def ttl_entries():
    """Actual storage lifetimes from RPC, not arithmetic estimates."""
    from stellar_sdk import Address, scval, xdr
    keys, labels = [], []

    def data(label, contract, key):
        labels.append(label)
        keys.append(xdr.LedgerKey(
            type=xdr.LedgerEntryType.CONTRACT_DATA,
            contract_data=xdr.LedgerKeyContractData(
                contract=Address(contract).to_xdr_sc_address(), key=key,
                durability=xdr.ContractDataDurability.PERSISTENT)).to_xdr())

    instance = xdr.SCVal(type=xdr.SCValType.SCV_LEDGER_KEY_CONTRACT_INSTANCE)
    for name, contract in CONTRACTS.items():
        data(f"{name}-instance", contract, instance)
    for name, digest in WASM.items():
        labels.append(f"{name}-code")
        keys.append(xdr.LedgerKey(
            type=xdr.LedgerEntryType.CONTRACT_CODE,
            contract_code=xdr.LedgerKeyContractCode(
                hash=xdr.Hash(bytes.fromhex(digest)))).to_xdr())
    kb = CONTRACTS["karatbid"]
    data("lot-1", kb, scval.to_vec([scval.to_symbol("Lot"), scval.to_uint64(1)]))
    for i in (1, 2):
        data(f"offer-{i}", kb, scval.to_vec([scval.to_symbol("Offer"), scval.to_uint64(i)]))
    data("batch-offers-1-0", kb, scval.to_vec(
        [scval.to_symbol("BatchOffers"), scval.to_uint64(1), scval.to_uint32(0)]))
    out = rpc("getLedgerEntries", {"keys": keys})
    found = {}
    for entry in out.get("entries") or []:
        found[labels[keys.index(entry["key"])]] = {
            "live_until_ledger": entry.get("liveUntilLedgerSeq"),
            "last_modified_ledger": entry.get("lastModifiedLedgerSeq")}
    return {"latest_ledger": out["latestLedger"],
            "entries": {label: found.get(label, "not returned") for label in labels}}


def collect():
    txs, headers = [], {}
    for label, digest, ledger in EXPECTED:
        got = rpc("getTransaction", {"hash": digest})
        hz = get(f"{HORIZON}/transactions/{digest}")
        check(got["status"] == "SUCCESS" and hz["successful"], f"{label} not successful")
        check(got["ledger"] == int(ledger) == hz["ledger"], f"{label} ledger moved")
        txs.append({"label": label, "hash": digest, "ledger": got["ledger"],
                    "rpc_status": got["status"], "horizon_successful": hz["successful"],
                    "created_at": hz["created_at"], "fee_charged": int(hz["fee_charged"]),
                    "source_account": hz["source_account"],
                    "envelope_xdr": got.get("envelopeXdr"), "result_xdr": got.get("resultXdr"),
                    "result_meta_xdr": got.get("resultMetaXdr"),
                    "events": got.get("events")})
        if ledger not in headers:
            h = get(f"{HORIZON}/ledgers/{ledger}")
            headers[ledger] = {"header_xdr": h["header_xdr"], "closed_at": h["closed_at"],
                               "protocol_version": h["protocol_version"]}
    settle = [t for t in txs if t["label"] == "settle"][0]
    events = rpc("getEvents", {"startLedger": settle["ledger"],
                               "endLedger": settle["ledger"] + 1,
                               "filters": [{"type": "contract",
                                            "contractIds": [CONTRACTS["testdollar"]]}]})
    kb, mock, dollar = CONTRACTS["karatbid"], CONTRACTS["labelled_mock"], CONTRACTS["testdollar"]
    reads = {
        "config": cli_read(kb, "config"),
        "get_lot_1": cli_read(kb, "get_lot", "--lot_id", "1"),
        "get_offer_1": cli_read(kb, "get_offer", "--offer_id", "1"),
        "get_offer_2": cli_read(kb, "get_offer", "--offer_id", "2"),
        "batch_offers_1_0": cli_read(kb, "batch_offers", "--lot_id", "1", "--batch_index", "0"),
        "best_offer_after_sale": cli_read(kb, "best_offer", "--lot_id", "1", "--batch_index", "0"),
        "upgrade_nonce": cli_read(kb, "upgrade_nonce"),
        "pending_upgrade": cli_read(kb, "pending_upgrade"),
        "live_reference_at_collection": cli_read(kb, "live_reference"),
        "mock_is_mock": cli_read(mock, "is_mock"),
        "payout_owner": cli_read(CONTRACTS["payout_account"], "owner"),
    }
    balances = {n: cli_read(dollar, "balance", "--id", a) for n, a in
                [("seller", ACCOUNTS["seller"]), ("refiner_a", ACCOUNTS["refiner_a"]),
                 ("refiner_b", ACCOUNTS["refiner_b"]), ("payout", CONTRACTS["payout_account"]),
                 ("karatbid", kb)]}
    effects = {t["label"]: get(f"{HORIZON}/transactions/{t['hash']}/effects?limit=50")
               ["_embedded"]["records"]
               for t in txs if t["label"] in ("settle", "withdraw", "mint-testdollar-b")}
    manifest = {
        "what": "Public sanitised evidence for the 2026-12-16 controlled testnet "
                "journey. One settled batch, not 27 trades. Labelled mock, "
                "TESTDOLLAR has no value, upgrade proposed and cancelled, never executed.",
        "network_passphrase": PASSPHRASE, "rpc": RPC, "horizon": HORIZON,
        "collected_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "contracts": CONTRACTS, "accounts": ACCOUNTS, "wasm": WASM,
        "dated_price": {"price_raw_8dp_usd_per_xaum_token": PRICE_RAW,
                        "timestamp": PRICE_TS,
                        "bound": "dated mainnet read seeded into a labelled mock; "
                                 "the contract cannot authenticate a mock seed"},
        "transactions": txs, "ledger_headers": headers,
        "settle_events": events.get("events") or [],
        "effects": effects, "reads": reads,
        "balances_at_collection": {n: int(v) for n, v in balances.items()},
        "storage_lifetimes_at_collection": ttl_entries(),
    }
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(manifest, indent=1))
    print(f"collected {MANIFEST} ({MANIFEST.stat().st_size} bytes)")
    return manifest


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--collect", action="store_true", help="read-only recollection")
    args = ap.parse_args()
    verify(collect() if args.collect else json.loads(MANIFEST.read_text()))
