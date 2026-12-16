// Node tests for index.html: pure helpers plus DOM behaviour (a small
// fake DOM built from the shipped markup, no dependency).
// Run: node web/calculator.test.js
const fs = require("fs");
const assert = require("assert");
const html = fs.readFileSync(__dirname + "/index.html", "utf8");
const script = html.split("<script>")[1].split("</script>")[0];
const pure = script.split("// PURE START")[1].split("// PURE END")[0]
  .replace(/^[^\n]*\n/, "");
const { evaluate, parseDecimal, units, verdictText, choiceText, RECORDED, PUBLISHED } =
  new Function(pure + "; return {evaluate, parseDecimal, units, verdictText, choiceText, RECORDED, PUBLISHED};")();
const clone = () => RECORDED.offers.map(o => ({ ...o }));

// Recorded synthetic terms exactly: 3,673.695 USD/token, 18k, 100 g.
let r = evaluate("3673.695", 18, "100");
assert.strictEqual(r.ref, 88584027686n);
assert.deepStrictEqual(r.nets, [79154826301n, 80997305471n]);
assert.strictEqual(r.best, 1);
assert.strictEqual(units(r.nets[1] - r.nets[0]), "184.2479170");
assert.ok(verdictText(r).includes("ahead by 184.2479170 TESTDOLLAR"));
// Contract fixture and exact decimal parsing, no binary floating point.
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
                   { refining: "-1" }, { assay: "0.00000001" }, { basis: "spot" }]) {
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
// One valid offer only; neither valid.
{ const o = clone(); o[0].refining = "9000";
  r = evaluate("3673.695", 18, "100", o);
  assert.strictEqual(r.best, 1);
  assert.ok(verdictText(r).startsWith("Only Synthetic B")); }
r = evaluate("3600", 8, "0.001");
assert.strictEqual(r.best, -1);
assert.ok(verdictText(r).startsWith("Neither synthetic offer"));
// Incompatible pairs decline with no invented nets, each reason named.
for (const basis of ["different-basis", "unknown", "outside-minimum"]) {
  const o = clone(); o[1].basis = basis;
  r = evaluate("3673.695", 18, "100", o);
  assert.ok(r.error.startsWith("Declined to rank."), basis);
  assert.strictEqual(r.nets, undefined);
  assert.ok(r.error.includes("no net is invented"));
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

// Default view is the captured replay; the other two start hidden.
assert.strictEqual(els["view-captured"].hidden, false);
assert.ok(els["view-hypothetical"].hidden && els["view-current"].hidden);
assert.strictEqual(els.price.value, "3673.695");
assert.strictEqual(els.karat.value, "18");
assert.ok(els.verdict.textContent.includes("184.2479170 TESTDOLLAR"));
assert.ok(els.rows.innerHTML.includes("8,099.7305471"));
// Switching views, then editing, never touches the captured receipt.
els["mode-captured"].checked = false; els["mode-hypothetical"].checked = true;
els["mode-hypothetical"].fire("change");
assert.ok(els["view-captured"].hidden && !els["view-hypothetical"].hidden);
els.price.value = "9000"; els.price.fire("input");
assert.ok(els.verdict.textContent.startsWith("Synthetic A ranks first"));
assert.ok(html.includes("B leads by 184.2479170") && html.includes("W ID 1"));
assert.ok(!els.verdict.textContent.includes("$")); // outputs are TESTDOLLAR
// An incompatible basis in the page declines and clears the rows.
els["basis-1"].value = "different-basis"; els["basis-1"].fire("input");
assert.ok(els.ref.textContent.startsWith("Declined to rank."));
assert.strictEqual(els.rows.innerHTML, "");
// Explanatory error, then reset restores the recorded synthetic terms.
els["bps-0"].value = "99999"; els["bps-0"].fire("input");
assert.ok(els.ref.textContent.includes("1 to 12,000"));
els.reset.fire("click");
assert.strictEqual(els.price.value, "3673.695");
assert.strictEqual(els["basis-1"].value, "agreed");
assert.ok(els.verdict.textContent.includes("184.2479170 TESTDOLLAR"));
// Published declines render with their source links.
for (const u of ["midwestrefineries.com", "dillongage.com/precious-metals-refining/faq-2/",
                 "RefiningFeeSchedule.pdf", "specialtymetals.squarespace.com"])
  assert.ok(els.published.innerHTML.includes(u), u);
// Truth labels and accessibility, in the shipped bytes.
for (const s of ["labelled mock", "TESTDOLLAR", "synthetic offers", "No users",
                 "no pilot", "no escrow", "no custody", "no assay",
                 "commercial compliance", "14 days", "never spot melt",
                 "Sold", "Settled", 'aria-live="polite"', "<caption>",
                 'for="price"', "scope=\"col\""])
  assert.ok(html.replace(/\s+/g, " ").includes(s), s);
assert.ok(!html.includes("seven days") && !html.includes("synthetic until"));
console.log("calculator: pure and DOM checks passed");
