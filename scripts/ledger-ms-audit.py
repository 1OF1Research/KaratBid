#!/usr/bin/env python3
"""CAP-0088 millisecond ordering audit for KaratBid journey transactions.

Usage: ledger-ms-audit.py [--horizon URL] <tx-hash|ledger> [...]
       ledger-ms-audit.py --self-test

Contracts still see whole seconds; the millisecond close time lives only
in the ledger header (StellarValue signedMs / emptyTxSetMs arms, Protocol
30). Horizon exposes that header as `header_xdr` but no millisecond field
of its own, so this script decodes the XDR itself (stdlib only), checks
closeTime == closeTimeMs // 1000 and that the header sequence is the
ledger asked for, then prints the rows in ledger order with millisecond
gaps and same-whole-second ledgers flagged. Bound: transactions in one
ledger share its close time; milliseconds order ledgers, never the
transactions inside one.
"""
import argparse, base64, json, struct, sys, urllib.request

def check(c,m):
    if not c: raise ValueError(m)

class Xdr:
    def __init__(self, b): self.b, self.i = b, 0
    def take(self, n):
        v = self.b[self.i:self.i+n]; check(len(v) == n, "truncated XDR"); self.i += n; return v
    def u32(self): return struct.unpack(">I", self.take(4))[0]
    def i32(self): return struct.unpack(">i", self.take(4))[0]
    def u64(self): return struct.unpack(">Q", self.take(8))[0]
    def opaque(self):
        n = self.u32(); v = self.take(n); self.take(-n % 4); return v
    def signature(self):  # LedgerCloseValueSignature: NodeID + opaque<64>
        check(self.i32() == 0, "node id is not ed25519"); self.take(32); self.opaque()

def parse_header(b):
    x = Xdr(b)
    version = x.u32(); x.take(32)          # previousLedgerHash
    x.take(32); close = x.u64()            # scpValue.txSetHash, closeTime
    for _ in range(x.u32()): x.opaque()    # upgrades<6>
    arm = x.i32(); ms = None
    if arm == 0: pass
    elif arm == 1: x.signature()
    elif arm == 2: x.take(64); x.u32(); x.signature()
    elif arm == 3: ms = x.u64(); x.signature()                    # signedMs
    elif arm == 4: ms = x.u64(); x.take(64); x.u32(); x.signature()  # emptyTxSetMs
    else: raise ValueError(f"unknown StellarValue arm {arm}")
    x.take(64); seq = x.u32()              # txSetResultHash, bucketListHash, ledgerSeq
    if ms is not None:
        check(ms // 1000 == close, f"closeTime {close} != closeTimeMs//1000 {ms//1000}")
    return {"protocol": version, "sequence": seq, "close_s": close, "close_ms": ms, "arm": arm}

def get(url):
    with urllib.request.urlopen(url, timeout=30) as r: return json.load(r)

def self_test():
    sig = struct.pack(">i", 0) + b"\x01"*32 + struct.pack(">I", 64) + b"\x02"*64
    h = (struct.pack(">I", 30) + b"\x00"*64 + struct.pack(">Q", 1_700_000_000)
         + struct.pack(">I", 0) + struct.pack(">iQ", 3, 1_700_000_000_123) + sig
         + b"\x00"*64 + struct.pack(">I", 42))
    r = parse_header(h)
    assert r == {"protocol": 30, "sequence": 42, "close_s": 1_700_000_000,
                 "close_ms": 1_700_000_000_123, "arm": 3}, r
    bad = bytearray(h); bad[84:92] = struct.pack(">Q", 1_700_000_001_000)
    try: parse_header(bytes(bad)); raise SystemExit("mismatched ms accepted")
    except ValueError: pass
    for bad_bytes in (h[:20], h[:80] + struct.pack(">i", 9) + h[84:]):
        try: parse_header(bad_bytes); raise SystemExit("bad header accepted")
        except ValueError: pass
    print("self-test ok: signedMs parsed; mismatch, truncation, unknown arm refused")

def main():
    a = argparse.ArgumentParser(); a.add_argument("--horizon", default="https://horizon-testnet.stellar.org")
    a.add_argument("--self-test", action="store_true"); a.add_argument("items", nargs="*"); a = a.parse_args()
    if a.self_test: return self_test()
    if not a.items: sys.exit("give transaction hashes and/or ledger sequences")
    rows = []
    for item in a.items:
        tx = None
        if len(item) == 64 and all(c in "0123456789abcdefABCDEF" for c in item):
            tx = item.lower(); seq = get(f"{a.horizon}/transactions/{tx}")["ledger"]
        else: seq = int(item)
        led = get(f"{a.horizon}/ledgers/{seq}")
        r = parse_header(base64.b64decode(led["header_xdr"]))
        check(r["sequence"] == seq, f"header seq {r['sequence']} != {seq}")
        rows.append({**r, "tx": tx, "closed_at": led.get("closed_at")})
    rows.sort(key=lambda r: r["sequence"])
    prev = None
    for r in rows:
        gap = "" if prev is None or r["close_ms"] is None or prev["close_ms"] is None else f" gap_ms={r['close_ms']-prev['close_ms']}"
        same = " SAME-WHOLE-SECOND-AS-PREVIOUS" if prev and r["close_s"] == prev["close_s"] and r["sequence"] != prev["sequence"] else ""
        if prev and r["close_ms"] is not None and prev["close_ms"] is not None and r["sequence"] > prev["sequence"]:
            check(r["close_ms"] > prev["close_ms"], "millisecond order contradicts ledger order")
        print(f"ledger={r['sequence']} protocol={r['protocol']} arm={r['arm']} close_s={r['close_s']} "
              f"close_ms={r['close_ms']} closed_at={r['closed_at']} tx={r['tx'] or '-'}{gap}{same}")
        prev = r

if __name__ == "__main__": main()
