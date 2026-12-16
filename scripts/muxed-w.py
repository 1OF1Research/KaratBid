#!/usr/bin/env python3
"""CAP-0084 W strkey: muxed-w.py <C... contract> <u64 id>  (or --self-test)

SEP-0023: version byte 22<<3, payload = 32-byte contract id + 8-byte
big-endian id, CRC16-XModem little-endian, base32 without padding.
Stdlib only, so the journey needs no extra SDK to name a payout.
"""
import base64, struct, sys

def check(c,m):
    if not c: raise ValueError(m)

def crc16(b):
    crc = 0
    for byte in b:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc

def decode(s):
    raw = base64.b32decode(s + "=" * (-len(s) % 8))
    check(len(raw) >= 3 and struct.unpack("<H", raw[-2:])[0] == crc16(raw[:-2]), "strkey checksum")
    return raw[0], raw[1:-2]

def encode(version, payload):
    raw = bytes([version]) + payload
    return base64.b32encode(raw + struct.pack("<H", crc16(raw))).decode().rstrip("=")

def muxed_w(contract, mux_id):
    version, payload = decode(contract)
    check(version == 2 << 3 and len(payload) == 32, "not a C... contract strkey")
    check(0 <= mux_id < 2**64, "id must be a u64")
    return encode(22 << 3, payload + struct.pack(">Q", mux_id))

if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        c = encode(2 << 3, bytes(range(32)))
        w = muxed_w(c, 424242)
        v, p = decode(w)
        assert w.startswith("W") and v == 22 << 3 and p[:32] == bytes(range(32))
        assert struct.unpack(">Q", p[32:])[0] == 424242
        for bad in (lambda: muxed_w(c[:-1]+"A",1), lambda: muxed_w(c,2**64), lambda: muxed_w(encode(6<<3,bytes(32)),1)):
            try: bad(); raise SystemExit("bad strkey/id accepted")
            except Exception: pass
        print(f"self-test ok: {c} + 424242 -> {w}; checksum/type/id bounds refused")
    else:
        print(muxed_w(sys.argv[1], int(sys.argv[2])))
