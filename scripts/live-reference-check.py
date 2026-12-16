#!/usr/bin/env python3
"""Validate a SEP-40 reference read before anyone trusts or seeds it.

Reads base, decimals, resolution and lastprice CLI output from the
environment (live-reference.sh), or runs synthetic refusal cases with
--self-test. Requires USD base, 8 decimals, a positive resolution, a
present price inside the contract's range with its full i128 value (both
limbs, never the low limb alone), a nonzero timestamp no more than 300
seconds ahead, and an age inside the bound. Ambiguity is refused. The
contract checks feed shape and age again at use; nothing here can
authenticate the source of a mock seed.
"""
import json, os, re, sys, time


def fail(message):
    raise SystemExit(f"reference refused: {message}")


def parse_price(text, rc):
    if rc == 0:
        try:
            value = json.loads(text)
        except json.JSONDecodeError:
            fail("lastprice output is not JSON")
        if not isinstance(value, dict) or "price" not in value or "timestamp" not in value:
            fail("lastprice is missing or None")
        return int(value["price"]), int(value["timestamp"])
    # Stellar CLI 30.0.1 can fail printing Sep40PriceData while embedding
    # the raw map; accept only that exact shape, with both i128 limbs.
    m = re.search(r"price\).*?hi: (-?\d+).*?lo: (\d+).*?timestamp\).*?U64\((\d+)\)"
                  r".*Missing Entry Sep40PriceData", text, re.S)
    if not m:
        fail("lastprice failed in an unrecognised shape")
    return (int(m.group(1)) << 64) | int(m.group(2)), int(m.group(3))


def validate(base, decimals, resolution, price_text, price_rc, now, max_age=43_200):
    try:
        base_value = json.loads(base)
    except json.JSONDecodeError:
        fail("base output is not JSON")
    if base_value != {"Other": "USD"}:
        fail(f"base is {base_value!r}, not USD")
    if json.loads(decimals) != 8:
        fail("decimals are not 8")
    resolution = json.loads(resolution)
    if not isinstance(resolution, int) or resolution <= 0:
        fail("resolution is not a positive integer")
    price, timestamp = parse_price(price_text, price_rc)
    if not 0 < price <= 10_000_000_000_000:
        fail("price outside the contract range")
    if timestamp <= 0:
        fail("timestamp is zero")
    if timestamp > now + 300:
        fail("timestamp more than 300 seconds ahead")
    if now - timestamp > max_age:
        fail(f"price age {now - timestamp}s past the {max_age}s bound")
    return price, timestamp, resolution


def self_test():
    now = 1_797_500_000
    good = ('{"Other": "USD"}', "8", "43200",
            '{"price": "367369500000", "timestamp": 1797499000}', 0)
    assert validate(*good, now) == (367_369_500_000, 1_797_499_000, 43_200)
    bad = [
        ('{"Other": "EUR"}', "8", "43200", good[3], 0),
        (good[0], "7", "43200", good[3], 0),
        (good[0], "8", "0", good[3], 0),
        (good[0], "8", "43200", "null", 0),
        (good[0], "8", "43200", '{"price": "0", "timestamp": 1797499000}', 0),
        (good[0], "8", "43200", '{"price": "10000000000001", "timestamp": 1797499000}', 0),
        (good[0], "8", "43200", '{"price": "5", "timestamp": 0}', 0),
        (good[0], "8", "43200", '{"price": "5", "timestamp": 1797500301}', 0),
        (good[0], "8", "43200", '{"price": "5", "timestamp": 1797456799}', 0),
        (good[0], "8", "43200", "some other error", 1),
    ]
    for case in bad:
        try:
            validate(*case, now)
            raise AssertionError(f"accepted {case}")
        except SystemExit:
            pass
    # The CLI print-error shape, both limbs: a nonzero high limb must not
    # be silently dropped into a plausible small price.
    err = ("price) I128(Int128Parts { hi: 1, lo: 5 }) timestamp) U64(1797499000) "
           "Missing Entry Sep40PriceData")
    try:
        validate(good[0], "8", "43200", err, 1, now)
        raise AssertionError("high limb dropped")
    except SystemExit:
        pass
    err = err.replace("hi: 1, lo: 5", "hi: 0, lo: 367369500000")
    assert validate(good[0], "8", "43200", err, 1, now)[0] == 367_369_500_000
    print("self-test ok: USD/8/resolution/price/age gates, both i128 limbs")


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        self_test()
    else:
        price, timestamp, resolution = validate(
            os.environ["KB_BASE"], os.environ["KB_DECIMALS"], os.environ["KB_RESOLUTION"],
            os.environ["KB_LASTPRICE"], int(os.environ["KB_LASTPRICE_RC"]), int(time.time()),
            int(os.environ.get("KARATBID_MAX_AGE_SECS", "43200")))
        print(f"price_raw={price} timestamp={timestamp} resolution={resolution} "
              f"(USD per XAUM token at 8 decimals; never spot melt)")
