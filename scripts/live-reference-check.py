#!/usr/bin/env python3
"""Validate a SEP-40 reference read before anyone trusts or seeds it.

Reads base, decimals, resolution and lastprice CLI output from the
environment (live-reference.sh), or runs synthetic refusal cases with
--self-test. Requires USD base, 8 decimals, a positive resolution, a
present price inside the contract's range with its full i128 value (both
limbs, never the low limb alone), a nonzero timestamp no more than 300
seconds ahead, and an age inside the bound. Integers are strict: a JSON
boolean or float is never an integer here (``true`` and ``1.8`` once
parsed as 1), and a decimal string must be canonical. The CLI-printer
fallback is accepted only when exactly one match exists. Ambiguity is
refused. The contract checks feed shape and age again at use; nothing
here can authenticate the source of a mock seed.

On success it prints one dated, inspectable JSON source record: oracle
and token ids, base, decimals, resolution, raw price and its own
timestamp, the read time, endpoints, and the raw CLI outputs. The
client (client/journey.py --source-record) re-validates every field
against testnet ledger time before any key or Friendbot step. A reading
is never re-dated.
"""
import datetime, json, os, re, sys, time


def fail(message):
    raise SystemExit(f"reference refused: {message}")


def strict_int(value, what):
    """An int, or a canonical decimal string. Never bool, never float."""
    if isinstance(value, bool) or isinstance(value, float):
        fail(f"{what} is a {'boolean' if isinstance(value, bool) else 'float'}, not an integer")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and re.fullmatch(r"-?(0|[1-9][0-9]*)", value):
        return int(value)
    fail(f"{what} is not a strict integer: {value!r}")


def parse_price(text, rc):
    if rc == 0:
        try:
            value = json.loads(text)
        except json.JSONDecodeError:
            fail("lastprice output is not JSON")
        if not isinstance(value, dict) or set(value) != {"price", "timestamp"}:
            fail("lastprice is missing, None, or carries unexpected fields")
        return strict_int(value["price"], "price"), strict_int(value["timestamp"], "timestamp")
    # Stellar CLI 30.0.1 can fail printing Sep40PriceData while embedding
    # the raw map; accept only that exact shape, both i128 limbs, and only
    # when it occurs exactly once.
    matches = re.findall(r"price\).*?hi: (-?\d+).*?lo: (\d+).*?timestamp\).*?U64\((\d+)\)"
                         r".*?Missing Entry Sep40PriceData", text, re.S)
    if len(matches) != 1:
        fail(f"lastprice failed in an unrecognised or ambiguous shape ({len(matches)} matches)")
    hi, lo, ts = matches[0]
    return (int(hi) << 64) | int(lo), int(ts)


def validate(base, decimals, resolution, price_text, price_rc, now, max_age=43_200):
    try:
        base_value = json.loads(base)
    except json.JSONDecodeError:
        fail("base output is not JSON")
    if base_value != {"Other": "USD"}:
        fail(f"base is {base_value!r}, not USD")
    try:
        decimals_value, resolution_value = json.loads(decimals), json.loads(resolution)
    except json.JSONDecodeError:
        fail("decimals or resolution output is not JSON")
    if strict_int(decimals_value, "decimals") != 8 or not isinstance(decimals_value, int):
        fail("decimals are not the integer 8")
    resolution = strict_int(resolution_value, "resolution")
    if not isinstance(resolution_value, int) or resolution <= 0:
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
        # Strict integers: the boolean and float forms a review reproduced
        # as 1, a boolean resolution, float decimals, padded strings.
        (good[0], "8", "43200", '{"price": true, "timestamp": 1797499000}', 0),
        (good[0], "8", "43200", '{"price": 1.8, "timestamp": 1797499000}', 0),
        (good[0], "8", "true", good[3], 0),
        (good[0], "8.0", "43200", good[3], 0),
        (good[0], "8", "43200", '{"price": "0367", "timestamp": 1797499000}', 0),
        (good[0], "8", "43200", '{"price": "5", "timestamp": 1797499000.0}', 0),
        (good[0], "8", "43200", '{"price": "5", "timestamp": 1797499000, "x": 1}', 0),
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
    try:  # two embedded maps are ambiguous, never a pick
        validate(good[0], "8", "43200", err + " " + err, 1, now)
        raise AssertionError("ambiguous fallback accepted")
    except SystemExit:
        pass
    print("self-test ok: USD/8/resolution/price/age gates, strict integers, "
          "both i128 limbs, unique fallback")


def main():
    if sys.argv[1:] == ["--self-test"]:
        return self_test()
    env = os.environ
    now = int(time.time())
    price, timestamp, resolution = validate(
        env["KB_BASE"], env["KB_DECIMALS"], env["KB_RESOLUTION"],
        env["KB_LASTPRICE"], int(env["KB_LASTPRICE_RC"]), now,
        int(env.get("KARATBID_MAX_AGE_SECS", "43200")))
    record = {
        "what": "dated unsigned read-only mainnet reference read; simulation "
                "only, no signing, no funds; USD per XAUM token at 8 "
                "decimals, never spot melt; never re-dated",
        "oracle_id": env["KB_ORACLE_ID"],
        "reference_token": env["KB_REFERENCE_TOKEN"],
        "base": "USD", "decimals": 8, "resolution_secs": resolution,
        "price_raw": price, "price_timestamp": timestamp,
        "read_at_unix": now,
        "read_at_utc": datetime.datetime.fromtimestamp(
            now, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rpc_url": env["KB_RPC_URL"],
        "network_passphrase": env["KB_NETWORK_PASSPHRASE"],
        "simulation_source_account": env["KB_SOURCE_ACCOUNT"],
        "simulation_source_bound": "any public mainnet account, simulation "
                                   "shape only; not a contact or counterparty",
        "raw_cli_output": {"base": env["KB_BASE"], "decimals": env["KB_DECIMALS"],
                           "resolution": env["KB_RESOLUTION"],
                           "lastprice": env["KB_LASTPRICE"],
                           "lastprice_returncode": int(env["KB_LASTPRICE_RC"])},
    }
    print(json.dumps(record, indent=2))


if __name__ == "__main__":
    main()
