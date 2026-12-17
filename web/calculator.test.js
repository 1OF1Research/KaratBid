// Node tests for index.html: pure helpers, the immutable receipts checked
// against the manifest files, DOM behaviour (a small fake DOM built from the
// shipped markup, no dependency), local links, and static CSS checks.
// The CSS checks are static text checks at narrow and desktop shapes, not a
// browser rendering: no browser ran here, and none is claimed.
// Run: node web/calculator.test.js
const fs = require("fs");
const path = require("path");
const assert = require("assert");
const html = fs.readFileSync(__dirname + "/index.html", "utf8");
const script = html.split("<script>")[1].split("</script>")[0];
const pure = script.split("// PURE START")[1].split("// PURE END")[0]
  .replace(/^[^\n]*\n/, "");
const { evaluate, parseDecimal, units, verdictText, choiceText, referenceValue,
        RECORDED, PUBLISHED, ASSESSMENT, ASSESSED, IMMUTABLE_RUNS } =
  new Function(pure + `; return {evaluate, parseDecimal, units, verdictText,
    choiceText, referenceValue, RECORDED, PUBLISHED, ASSESSMENT, ASSESSED,
    IMMUTABLE_RUNS};`)();
const clone = () => JSON.parse(JSON.stringify(RECORDED.offers));

// Recorded synthetic terms exactly: 3,673.695 USD/token, 18k, 100 g. This
// preset is the one scenario that arrives assessed.
let r = evaluate("3673.695", 18, "100");
assert.strictEqual(r.ref, 88584027686n);
assert.deepStrictEqual(r.nets, [79154826301n, 80997305471n]);
assert.strictEqual(r.best, 1);
assert.strictEqual(units(r.nets[1] - r.nets[0]), "184.2479170");
assert.ok(verdictText(r).includes("ahead by 184.2479170 TESTDOLLAR"));
// Run 3 arithmetic, and a contract fixture. Exact decimals, no floats.
r = evaluate("3701.293", 18, "100");
assert.strictEqual(r.ref, 89249499914n);
assert.deepStrictEqual(r.nets, [79787024918n, 81609539920n]);
r = evaluate("3600.00", 18, "100");
assert.strictEqual(r.ref, 86807015735n);
assert.deepStrictEqual(r.nets, [77466664948n, 79362454476n]);
assert.strictEqual(parseDecimal("3677.605", 8), 367760500000n);
assert.strictEqual(units(80997305471n), "8,099.7305471");
assert.strictEqual(units(5000000000n), "500.0000000");
// Invalid batch inputs the contract refuses.
for (const args of [
  ["3600", 18, "0"], ["x", 18, "100"], ["-1", 18, "100"],
  ["3600.000000001", 18, "100"], ["3600", 18, "100.0001"],
  ["100000.00000001", 18, "100"], ["3600", 12, "100"],
  ["3600", 18, "10000.001"], ["0", 18, "100"], ["0.00000001", 8, "0.001"],
]) assert.ok(evaluate(...args).error, JSON.stringify(args));
assert.ok(!evaluate("3600", 8, "100").error && !evaluate("3600", 9, "100").error);
// Editable terms keep integer bounds: bps 1..12,000 whole, deductions 7dp.
for (const bad of [{ bps: "0" }, { bps: "12001" }, { bps: "95.5" },
                   { refining: "-1" }, { assay: "0.00000001" }]) {
  const o = clone(); Object.assign(o[0], bad);
  assert.ok(evaluate("3673.695", 18, "100", o).error, JSON.stringify(bad));
}
{ // three deductions really are three, and bps really is editable
  const o = clone(); o[1] = { ...o[1], bps: "9200", refining: "20", handling: "20", assay: "10" };
  assert.strictEqual(evaluate("3673.695", 18, "100", o).nets[1], 80997305471n);
  o[1].bps = "12000";
  assert.ok(evaluate("3673.695", 18, "100", o).nets[1] > 80997305471n);
}
// Exact tie (review plant 2026-12-16): 6,220.69536, 18k, 100 g.
r = evaluate("6220.69536", 18, "100");
assert.strictEqual(r.ref, 150000000000n);
assert.deepStrictEqual(r.nets, [137500000000n, 137500000000n]);
assert.strictEqual(verdictText(r),
  "Equal quoted net. Synthetic A ranks first because it was entered first. The seller chooses.");
// Ranking reversal: past the tie the higher headline wins despite deductions.
r = evaluate("9000", 18, "100");
assert.strictEqual(r.best, 0);
assert.ok(verdictText(r).startsWith("Synthetic A ranks first by quoted net, ahead by "));
// One viable offer only; no viable offer.
{ const o = clone(); o[0].refining = "9000";
  r = evaluate("3673.695", 18, "100", o);
  assert.strictEqual(r.best, 1);
  assert.ok(verdictText(r).startsWith("Only Synthetic B")); }
r = evaluate("3600", 8, "0.001");
assert.strictEqual(r.best, -1);
assert.ok(verdictText(r).startsWith("Neither synthetic offer"));

// --- Comparability before fees: declines carry no nets at all ---
const declined = (o, what) => {
  const out = evaluate("3673.695", 18, "100", o);
  assert.ok(out.error && out.error.startsWith("Declined to rank."), what + ": " + out.error);
  assert.strictEqual(out.nets, undefined, what + " must invent no net");
  assert.strictEqual(out.best, undefined, what + " must imply no choice");
  return out;
};
assert.deepStrictEqual(ASSESSMENT.map(d => d.key),
  ["basis", "eligibility", "firmness", "assay", "priceDay", "unit", "charges", "payment"]);
{ // unknown plus a blank fee: a decline naming both, never a numeric error
  const o = clone(); o[1].assessment.basis = "unknown"; o[1].handling = "";
  const out = declined(o, "unknown plus blank fee");
  assert.ok(out.error.includes("basis is unknown"), out.error);
  assert.ok(out.error.includes("handling deduction is missing"), out.error);
  assert.ok(!out.error.includes("must be zero or more"), "fee parsing must not come first");
}
{ const o = clone(); o[1].assessment.basis = "different";
  assert.ok(declined(o, "mismatched basis").error.includes("a different basis")); }
{ const o = clone(); o[0].assessment.eligibility = "below-minimum";
  assert.ok(declined(o, "below minimum").error.includes("below a minimum")); }
{ // unconfirmed edits: every answer back at unassessed declines, named
  const o = clone();
  o[1].assessment = Object.fromEntries(ASSESSMENT.map(d => [d.key, "unassessed"]));
  const out = declined(o, "unconfirmed edits");
  for (const d of ASSESSMENT)
    assert.ok(out.error.toLowerCase().includes(d.label.toLowerCase()), d.key);
}
{ // each question on its own can stop a ranking
  const bad = { firmness: "not-firm", assay: "pending-or-different",
    priceDay: "different", unit: "different", charges: "incomplete",
    eligibility: "unknown", payment: "unknown" };
  for (const [k, v] of Object.entries(bad)) {
    const o = clone(); o[1].assessment[k] = v; declined(o, k + "=" + v);
  }
  const o = clone(); o[1].assessment.basis = "spot"; // not an answer at all
  assert.ok(declined(o, "invented answer").error.includes("unassessed"));
}
{ // cash against credit is not one number; credit against credit can rank
  const o = clone(); o[1].assessment.payment = "credit";
  assert.ok(declined(o, "cash against credit").error.includes("cash and credit"));
  o[0].assessment.payment = "credit";
  assert.strictEqual(evaluate("3673.695", 18, "100", o).best, 1);
}
{ // a known zero is 0 and ranks; a blank is missing, named, and declines
  const o = clone(); o[1].handling = "0"; o[1].assay = "0.0000000";
  assert.strictEqual(evaluate("3673.695", 18, "100", o).nets[1], 80997305471n);
  o[1].handling = "  ";
  assert.ok(declined(o, "blank fee").error
    .includes("handling deduction is missing (enter 0 only if zero is known)"));
  const p = clone(); p[0].bps = "";
  assert.ok(declined(p, "blank headline").error.includes("headline basis points are missing"));
}
// Seller choosing the lower net, clearly labelled; ranking is advisory.
r = evaluate("3673.695", 18, "100");
assert.ok(choiceText(r, 0).includes("Labelled example: the seller chose the lower net"));
assert.ok(choiceText(r, 1).includes("The seller chose Synthetic B"));
assert.strictEqual(choiceText(r, -1), "");
// Published terms carry sources and verdicts, never a net.
assert.strictEqual(PUBLISHED.length, 3);
for (const p of PUBLISHED) {
  assert.ok(p.url.startsWith("https://") && !("net" in p), p.name);
}
assert.ok(PUBLISHED[2].verdict.startsWith("Outside published standard terms. Custom quote needed."));
assert.ok(PUBLISHED[1].verdict.includes("not measured against a real $10,000"));

// --- Immutable receipts, bound to their own manifest files ---
assert.deepStrictEqual(IMMUTABLE_RUNS.map(x => x.id),
  ["original", "client", "client-safety"]);
for (const run of IMMUTABLE_RUNS) {
  const m = JSON.parse(fs.readFileSync(path.join(__dirname, run.manifest), "utf8"));
  const lot = m.reads.get_lot_1;
  const tx = Object.fromEntries(m.transactions.map(t => [t.label, t]));
  assert.strictEqual(run.collected, m.collected_at_utc, run.id);
  assert.deepStrictEqual(run.contracts, m.contracts, run.id + " contracts");
  assert.strictEqual(run.priceRaw, lot.snapshot_price_raw);
  assert.strictEqual(run.snapshot, lot.snapshot_timestamp);
  assert.strictEqual(run.created, lot.created_at);
  assert.strictEqual(run.expires, lot.expires_at);
  assert.deepStrictEqual(run.batch, lot.batches[0], run.id + " batch");
  assert.strictEqual(run.w, lot.payout_strkey);
  assert.strictEqual(run.payoutId, lot.payout_id);
  for (const label of ["settle", "withdraw"])
    assert.deepStrictEqual(run[label],
      { hash: tx[label].hash, ledger: tx[label].ledger }, run.id + " " + label);
  assert.strictEqual(m.settle_events[0].txHash, run.settle.hash, run.id + " event");
  const ref = referenceValue(BigInt(run.priceRaw), run.batch.karat,
    BigInt(run.batch.gross_mg));
  assert.strictEqual(ref, BigInt(run.batch.reference), run.id + " reference recomputes");
  run.offers.forEach((o, i) => {
    const src = m.reads["get_offer_" + (i + 1)];
    for (const k of Object.keys(o)) assert.strictEqual(o[k], src[k], `${run.id} offer ${i} ${k}`);
    assert.strictEqual(ref * BigInt(o.payout_bps) / 10000n - BigInt(o.refining)
      - BigInt(o.handling) - BigInt(o.assay), BigInt(o.net), run.id + " net recomputes");
  });
}
// Same amounts, different receipts: runs 1 and 2 must not be interchangeable.
assert.strictEqual(IMMUTABLE_RUNS[0].offers[1].net, IMMUTABLE_RUNS[1].offers[1].net);
for (const k of ["settle", "withdraw"])
  assert.notStrictEqual(IMMUTABLE_RUNS[0][k].hash, IMMUTABLE_RUNS[1][k].hash);
assert.notStrictEqual(IMMUTABLE_RUNS[0].w, IMMUTABLE_RUNS[1].w);

// --- DOM behaviour, from the shipped markup ---
class El {
  constructor(tag, attrs) {
    this.tag = tag; this.listeners = {}; this.textContent = ""; this._html = "";
    this.checked = /\bchecked\b/.test(attrs); this.hidden = /\bhidden\b/.test(attrs);
    this.value = (attrs.match(/\bvalue="([^"]*)"/) || [])[1] || "";
  }
  set innerHTML(v) { this._html = v; register(v); }
  get innerHTML() { return this._html; }
  addEventListener(t, f) { (this.listeners[t] ||= []).push(f); }
  fire(t) { (this.listeners[t] || []).forEach(f => f()); }
}
const els = {};
function register(markup) {
  for (const m of markup.matchAll(/<(\w+)((?:[^>]*?\bid="([^"]+)")[^>]*)>/g)) {
    const el = new El(m[1], m[2]); els[m[3]] = el;
    if (m[1] === "select") { // selected option, else the first
      const body = markup.slice(m.index).split("</select>")[0];
      const opts = [...body.matchAll(/<option([^>]*)>([^<]*)/g)];
      const pick = opts.find(o => /\bselected\b/.test(o[1])) || opts[0];
      el.value = (pick[1].match(/\bvalue="([^"]*)"/) || [])[1] ?? pick[2];
    }
  }
}
register(html.split("<script>")[0]);
new Function("document", script)({ getElementById: id => els[id] });
const reassess = i => { // answer all eight questions for one offer again
  ASSESSMENT.forEach(d => els["assess-" + d.key + "-" + i].value = ASSESSED[d.key]);
  els["assess-payment-" + i].fire("input");
};

// Default view is run 1's captured replay; the other two views start hidden.
assert.strictEqual(els["view-captured"].hidden, false);
assert.ok(els["view-hypothetical"].hidden && els["view-current"].hidden);
assert.strictEqual(els["captured-run"].value, "original");
const run1 = els["captured-receipt"].innerHTML;
assert.ok(run1.includes(IMMUTABLE_RUNS[0].settle.hash) && run1.includes("184.2479170"));
assert.ok(run1.includes("W ID 1") && run1.includes("Sold") && run1.includes("Settled"));
// Each run shows its own receipt whole, and no other run's hashes.
for (const run of IMMUTABLE_RUNS) {
  els["captured-run"].value = run.id; els["captured-run"].fire("change");
  const shown = els["captured-receipt"].innerHTML;
  for (const own of [run.settle.hash, run.withdraw.hash, run.w,
                     ...Object.values(run.contracts), units(BigInt(run.offers[1].net))])
    assert.ok(shown.includes(own), run.id + " shows " + own);
  for (const other of IMMUTABLE_RUNS.filter(x => x.id !== run.id))
    assert.ok(!shown.includes(other.settle.hash) && !shown.includes(other.w),
      run.id + " must not carry " + other.id);
  assert.ok(shown.includes("python3 scripts/replay.py --run " + run.id));
}
els["captured-run"].value = "original"; els["captured-run"].fire("change");
assert.strictEqual(els["captured-receipt"].innerHTML, run1);

// The hypothetical preset ranks; comparability fields come before fee fields.
assert.strictEqual(els.price.value, "3673.695");
assert.strictEqual(els.karat.value, "18");
assert.ok(els.verdict.textContent.includes("184.2479170 TESTDOLLAR"));
assert.ok(els.rows.innerHTML.includes("8,099.7305471"));
const fields = els["offer-fields"].innerHTML;
assert.ok(fields.indexOf("assess-basis-0") < fields.indexOf('id="refining-0"'),
  "questions before fee amounts");
els["mode-captured"].checked = false; els["mode-hypothetical"].checked = true;
els["mode-hypothetical"].fire("change");
assert.ok(els["view-captured"].hidden && !els["view-hypothetical"].hidden);

// An edit unassesses, declines, and removes the stale result whole.
els.price.value = "9000"; els.price.fire("input");
for (const i of [0, 1]) for (const d of ASSESSMENT)
  assert.strictEqual(els["assess-" + d.key + "-" + i].value, "unassessed",
    "batch edit resets " + d.key + "-" + i);
assert.ok(els.ref.textContent.startsWith("Declined to rank."));
assert.strictEqual(els.rows.innerHTML, "", "stale rows removed");
assert.strictEqual(els.verdict.textContent, "", "stale verdict removed");
assert.ok(!els.ref.textContent.includes("8,099.7305471"), "no stale net left standing");
// Answering the questions again ranks the edited terms: the reversal.
reassess(0); reassess(1);
assert.ok(els.verdict.textContent.startsWith("Synthetic A ranks first"));
assert.ok(!els.verdict.textContent.includes("$")); // outputs are TESTDOLLAR
// One offer's edit unassesses only that offer.
els["refining-1"].value = "60"; els["refining-1"].fire("input");
assert.strictEqual(els["assess-basis-1"].value, "unassessed");
assert.strictEqual(els["assess-basis-0"].value, "same");
assert.strictEqual(els.rows.innerHTML, "");
// Unknown plus a blank fee in the page: decline naming the missing input.
reassess(1);
els["handling-1"].value = ""; els["assess-basis-1"].value = "unknown";
els["assess-basis-1"].fire("input");
assert.ok(els.ref.textContent.includes("handling deduction is missing"));
assert.strictEqual(els.rows.innerHTML, "");
// A numeric bound still speaks once terms are assessed; reset restores all.
els.reset.fire("click");
els["bps-0"].value = "99999"; els["bps-0"].fire("input");
reassess(0);
assert.ok(els.ref.textContent.includes("1 to 12,000"));
els.reset.fire("click");
assert.strictEqual(els.price.value, "3673.695");
assert.strictEqual(els["assess-basis-1"].value, "same");
assert.ok(els.verdict.textContent.includes("184.2479170 TESTDOLLAR"));
// No edit above touched the immutable receipt, byte for byte.
assert.strictEqual(els["captured-receipt"].innerHTML, run1);
// Published declines render with their source links.
for (const u of ["midwestrefineries.com", "dillongage.com/precious-metals-refining/faq-2/",
                 "RefiningFeeSchedule.pdf", "specialtymetals.squarespace.com"])
  assert.ok(els.published.innerHTML.includes(u), u);

// --- Local links, labels, keyboard shape, static CSS (not a rendering) ---
const local = [...(html + els["captured-receipt"].innerHTML)
  .matchAll(/href="(\.\.\/[^"]+)"/g)].map(m => m[1]);
for (const run of IMMUTABLE_RUNS) local.push(run.manifest);
assert.ok(local.length >= 5);
for (const href of new Set(local))
  assert.ok(fs.existsSync(path.join(__dirname, href)), "local link resolves: " + href);
for (const markup of [fields, html.split("<script>")[0]]) {
  for (const m of markup.matchAll(/<(?:input|select)[^>]*\bid="([^"]+)"/g)) {
    if (m[1].startsWith("mode-")) continue; // radios sit inside their labels
    assert.ok(markup.includes(`for="${m[1]}"`), "label for " + m[1]);
  }
}
assert.strictEqual((html.match(/<label><input type="radio"/g) || []).length, 3);
assert.ok(!html.includes("tabindex"), "native controls keep native keyboard order");
assert.ok(html.includes(":focus-visible"), "visible focus");
// Static shapes only: a narrow rule and a desktop measure, scrolling tables,
// wrapping hashes. A real browser pass remains its own separate check.
for (const css of ['name="viewport"', "max-width:780px", "@media (max-width:560px)",
                   "box-sizing:border-box", "overflow-x:auto",
                   "overflow-wrap:anywhere", "min-width:0"])
  assert.ok(html.includes(css), "static CSS: " + css);
assert.ok(!html.includes("text-overflow") && !html.includes("…"),
  "no clipped or shortened hashes");
assert.ok(run1.includes(IMMUTABLE_RUNS[0].settle.hash), "whole hash shown");
// Truth labels and accessibility, in the shipped bytes.
for (const s of ["labelled mock", "TESTDOLLAR", "synthetic offers", "No users",
                 "no pilot", "no escrow", "no custody", "no assay",
                 "commercial compliance", "14 days", "never spot melt",
                 'aria-live="polite"', "<caption>", 'for="price"',
                 'for="captured-run"', "scope=\"col\"",
                 "Same integer quote formula for supported inputs",
                 "The UI also bounds deduction entry",
                 "machine clock is never used as ledger time"])
  assert.ok(html.replace(/\s+/g, " ").includes(s), s);
assert.ok(!html.includes("seven days") && !html.includes("Identical bounds"));
console.log("calculator: pure, manifest-bound receipt, DOM, local-link and " +
  "static CSS checks passed (static CSS only, no browser rendering)");
