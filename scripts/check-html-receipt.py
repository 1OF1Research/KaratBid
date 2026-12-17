#!/usr/bin/env python3
"""Check the HTML run 1 receipt against its manifest, programmatically.

Read-only, standard library only, no network. Every expected value is
derived from evidence/2026-12-16/manifest.json -- price and its time,
batch, both offers and nets, the lead, settlement and withdrawal hashes,
settlement ledger, W payout and id, Sold and Settled -- never typed a
second time here, so the page and the manifest cannot quietly disagree.
Layout is not checked: a value may appear in its decimal or its whole
unit form, with or without thousands commas, so rewording the page does
not break the check and changing a number does. Other runs may appear on
the page beside run 1; this checks that run 1's own receipt is present
and exact, not that it is alone. It proves agreement between two local
files, nothing about a network.

  python3 scripts/check-html-receipt.py
  python3 scripts/check-html-receipt.py --self-test
"""
import argparse, datetime, html as html_module, json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def decimal(units, places=7):
    scale = 10 ** places
    return f"{units // scale}.{units % scale:0{places}d}"


def normalise(text):
    text = html_module.unescape(text)
    text = re.sub(r"(?<=\d),(?=\d)", "", text)      # thousands commas only
    return re.sub(r"\s+", " ", text)


def expected(manifest):
    """Name -> the forms that value may honestly take on the page."""
    lot = manifest["reads"]["get_lot_1"]
    batch = lot["batches"][0]
    a, b = manifest["reads"]["get_offer_1"], manifest["reads"]["get_offer_2"]
    txs = {t["label"]: t for t in manifest["transactions"]}
    price = manifest["dated_price"]["price_raw_8dp_usd_per_xaum_token"]
    ts = manifest["dated_price"]["timestamp"]
    reference, net_a, net_b = int(batch["reference"]), int(a["net"]), int(b["net"])
    if (int(lot["snapshot_price_raw"]), lot["snapshot_timestamp"]) != (price, ts):
        raise SystemExit("manifest lot snapshot contradicts its dated price")
    if batch["status"] != "Sold" or b["status"] != "Settled" or net_b <= net_a:
        raise SystemExit("manifest is not the sold run 1 receipt this checks")
    price_text = decimal(price, 8)
    when = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc)
    return {
        "price": [price_text, price_text.rstrip("0").rstrip("."), str(price)],
        "price time": [when.strftime("%Y-%m-%d %H:%M:%S"),
                       when.strftime("%Y-%m-%dT%H:%M:%SZ"), str(ts)],
        "karat": [f"{batch['karat']}k", f"{batch['karat']} karat"],
        "gross": [str(batch["gross_mg"]), f"{batch['gross_mg'] // 1000} g"],
        "reference": [decimal(reference), str(reference)],
        "offer A headline": [str(a["payout_bps"]), f"{a['payout_bps'] // 100}%"],
        "offer B headline": [str(b["payout_bps"]), f"{b['payout_bps'] // 100}%"],
        "offer A refining": [decimal(int(a["refining"])), str(int(a["refining"]))],
        "offer B refining": [decimal(int(b["refining"])), str(int(b["refining"]))],
        "offer A net": [decimal(net_a), str(net_a)],
        "offer B net": [decimal(net_b), str(net_b)],
        "lead": [decimal(net_b - net_a), str(net_b - net_a)],
        "settlement hash": [txs["settle"]["hash"]],
        "settlement ledger": [str(txs["settle"]["ledger"])],
        "withdrawal hash": [txs["withdraw"]["hash"]],
        "W payout": [lot["payout_strkey"]],
        "W id": [f"W ID {lot['payout_id']}", f"to_muxed_id {lot['payout_id']}",
                 f"to_muxed_id` {lot['payout_id']}", f"id {lot['payout_id']}"],
        "sold batch": ["Sold"],
        "settled offer": ["Settled"],
        "manifest link": ["evidence/2026-12-16/manifest.json"],
    }


def check(page, manifest):
    text = normalise(page)
    return [name for name, forms in expected(manifest).items()
            if not any(normalise(form) in text for form in forms)]


def self_test(page, manifest):
    assert check(page, manifest) == [], check(page, manifest)
    # A broken receipt must fail by name: every form of one value moved,
    # one value at a time, in a local copy only.
    for name in ("offer B net", "lead", "settlement hash", "withdrawal hash",
                 "settlement ledger", "W payout", "reference", "manifest link"):
        broken = page
        for form in expected(manifest)[name]:
            # Move the plain form and its thousands-comma spelling.
            broken = broken.replace(form, "MOVED")
            if form.isdigit() or re.fullmatch(r"\d+\.\d+", form):
                whole, dot, frac = form.partition(".")
                broken = broken.replace(f"{int(whole):,}{dot}{frac}", "MOVED")
        assert name in check(broken, manifest), (name, check(broken, manifest))
    # Rewording and comma changes alone do not break an exact receipt.
    assert check(page.replace(",", ""), manifest) == []
    print("self-test ok: run 1 receipt exact against the manifest; moved net, "
          "lead, hashes, ledger, W payout, reference and manifest link refused")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--html", default=str(ROOT / "web/index.html"))
    ap.add_argument("--manifest",
                    default=str(ROOT / "evidence/2026-12-16/manifest.json"))
    ap.add_argument("--self-test", action="store_true")
    cfg = ap.parse_args()
    page = Path(cfg.html).read_text()
    manifest = json.loads(Path(cfg.manifest).read_text())
    if cfg.self_test:
        return self_test(page, manifest)
    missing = check(page, manifest)
    if missing:
        print(f"HTML receipt disagrees with the run 1 manifest: {missing}",
              file=sys.stderr)
        sys.exit(1)
    print(f"html receipt ok: {len(expected(manifest))} run 1 values derived from "
          "the manifest and present exact; local agreement only")


if __name__ == "__main__":
    main()
