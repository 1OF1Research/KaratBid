// Node test for the pure calculator section shipped in index.html.
// Run: node web/calculator.test.js
const fs = require("fs");
const assert = require("assert");
const html = fs.readFileSync(__dirname + "/index.html", "utf8");
const pure = html.split("// PURE START")[1].split("// PURE END")[0]
  .replace(/^[^\n]*\n/, "");
const { evaluate, parseDecimal, usd, verdictText } =
  new Function(pure + "; return {evaluate, parseDecimal, usd, verdictText};")();

// Contract test fixture exactly: synthetic $3,600, 18k, 100 g.
let r = evaluate("3600.00", 18, "100");
assert.strictEqual(r.ref, 86807015735n);
assert.deepStrictEqual(r.nets, [77466664948n, 79362454476n]);
assert.strictEqual(r.best, 1);
// Exact decimal parsing, no binary floating point.
assert.strictEqual(parseDecimal("3677.605", 8), 367760500000n);
assert.strictEqual(parseDecimal("0.001", 3), 1n);
assert.strictEqual(usd(79362454476n), "$7,936.2454476");
// Planted faults the old page got wrong: zero/invalid input declared a
// winner or threw; the contract refuses all of these.
for (const args of [
  ["3600", 18, "0"], ["x", 18, "100"], ["-1", 18, "100"],
  ["3600.000000001", 18, "100"], ["3600", 18, "100.0001"],
  ["100000.00000001", 18, "100"], ["3600", 12, "100"],
  ["3600", 18, "10000.001"], ["0", 18, "100"],
]) assert.ok(evaluate(...args).error, JSON.stringify(args));
// A valid tiny batch can have no placeable synthetic offer: no winner.
r = evaluate("3600", 8, "0.001");
assert.strictEqual(r.best, -1);
assert.ok(r.nets.every((n) => n <= 0n));
// Contract-supported 8k and 9k are accepted.
assert.ok(!evaluate("3600", 8, "100").error);
assert.ok(!evaluate("3600", 9, "100").error);
// Plant-proved 2026-12-15: this returned ref 0n with no error.
assert.ok(evaluate("0.00000001", 8, "0.001").error);
// Exact tie (review plant 2026-12-16): synthetic 6220.69536 USD per
// token, 18k, 100 g gives reference 15,000 and equal nets 13,750; the
// old page declared a winner. Ties rank the earlier offer first, and
// the seller chooses either way.
r = evaluate("6220.69536", 18, "100");
assert.strictEqual(r.ref, 150000000000n);
assert.deepStrictEqual(r.nets, [137500000000n, 137500000000n]);
assert.strictEqual(verdictText(r),
  "Equal quoted net. Refiner A ranks first because it was entered first. The seller chooses.");
assert.ok(verdictText(evaluate("3600.00", 18, "100")).startsWith(
  "Refiner B ranks first by quoted net. The seller chooses."));
assert.ok(verdictText(evaluate("9000", 18, "100")).startsWith(
  "Refiner A ranks first by quoted net."));
// The recorded journey figures, as a fixture: 3673.695, 18k, 100 g.
r = evaluate("3673.695", 18, "100");
assert.strictEqual(r.ref, 88584027686n);
assert.deepStrictEqual(r.nets, [79154826301n, 80997305471n]);
console.log("calculator: all checks passed");
