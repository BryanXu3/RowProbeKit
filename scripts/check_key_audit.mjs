// Offline differential check. Execute only the local page code. Test documents
// travel as JSON strings so duplicate names and number spellings survive intact.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";

const [option, python, ...extra] = process.argv.slice(2);
if (option !== undefined && (option !== "--python" || !python || extra.length)) {
  console.error("Usage: node scripts/check_key_audit.mjs [--python /path/to/python3]");
  process.exit(2);
}
const root = new URL("../", import.meta.url);
const read = path => readFileSync(new URL(path, root), "utf8");
const page = ["src/rowprobekit/templates/reader.js", "src/rowprobekit/templates/review.js",
  "site/key-audit.js"].map(read).join("\n");
const {readKeyPlan, inspectKeys} = runInNewContext(page + "\n({readKeyPlan, inspectKeys})",
  {TextEncoder}, {filename: "key-audit-page.js"});

const cases = [];
function add(label, plan, omit = null, valid = true, padding = 0) {
  cases.push({label, raw: typeof plan === "string" ? plan : JSON.stringify(plan), omit, valid, padding});
}
const reject = (label, plan, omit) => add(label, plan, omit, false);
const subsets = items => Array.from({length: (1 << items.length) - 1},
  (_, i) => items.filter((_, j) => (i + 1) & (1 << j)));
const base = {format: "rowprobekit/keys-v1", target: "t", match: ["x"], records: {t: {x: 0}}};
const pickup = read("examples/pickup.keys.json");
add("one record, implicit key", base);
add("pickup", pickup);
const example = JSON.parse(pickup);
for (const omit of subsets(example.match)) add(`pickup -${omit}`, pickup, omit);

// Saved filters must affect row eligibility and the focused report together.
// A null page argument clears the saved selection without editing the fixture.
for (const omit of [[], ...subsets(example.match)]) {
  const plan = {...example, omit: omit.slice().reverse()};
  add(`saved -${omit}`, plan);
  add(`override saved -${omit}`, plan, ["account"]);
  assert.deepEqual(inspectKeys(plan), inspectKeys(example, omit.length ? omit : null));
  assert.deepEqual(inspectKeys(plan, null), inspectKeys(example));
  assert.deepEqual(plan.omit, omit.slice().reverse());
}
for (const bad of [null, false, 0, "", "x", {}, [null], [[]], ["x", "x"], ["missing"], ["x!"]]) {
  const plan = {...base, omit: bad};
  reject(`invalid saved omit ${JSON.stringify(bad)}`, plan);
  reject(`overridden invalid saved omit ${JSON.stringify(bad)}`, plan, ["x"]);
  assert.throws(() => inspectKeys(plan, null), {message: "omit"});
}

// All subsets of seven possible competitors in a fixed three-bit row order,
// with every nonempty omission. Preserve rows on both sides of the target.
const match = ["site", "account", "ticket"], groups = subsets(match);
const row = bits => ({site: bits & 1, account: bits >> 1 & 1, ticket: bits >> 2 & 1, display: bits % 3});
for (let selection = 0; selection < 128; selection++) {
  const records = {};
  for (const i of [7, 1, 4, 0, 3, 6, 2, 5]) {
    if (!i || selection & (1 << (i - 1))) records[i ? "r" + i : "t"] = row(i);
  }
  for (const omit of groups) {
    add(`default key ${selection} -${omit}`, {...base, records, match, project: ["display"]}, omit);
  }
}
// Every nonempty family of unique keys. A row differing on all three
// columns always respects these keys. Reverse key order to check normalization.
for (const family of subsets(groups)) {
  const unique = family.map(group => group.slice().reverse());
  const plan = {...base, records: {t: row(0), after: row(7)}, match, unique};
  add(`unique ${JSON.stringify(unique)}`, plan, ["ticket", "site"]);
}
const composite = {...base, match, unique: [["ticket", "site"], ["account", "ticket"]],
  records: {ahead: row(3), t: row(0), behind: row(4), last: row(7)}};
for (const omit of groups) add(`composite -${omit}`, composite, omit);
reject("unique collision between competitors",
  {...composite, records: {...composite.records, extra: {...row(3), account: 2}}});
reject("repeated composite key", {...composite, unique: [["site", "ticket"], ["ticket", "site"]]});

const display = {"钟": [null, 0, true], ["__proto__"]: {"𝄞": "\u0061:\"{b}\\.1e2"}};
const reordered = {["__proto__"]: display.__proto__, "钟": [null, 0, true]};
const typed = [false, 0, "0", true, 1, "1", "é", "e\u0301", "🚲",
  Number.MIN_SAFE_INTEGER, Number.MAX_SAFE_INTEGER];
const records = Object.fromEntries(typed.map((key, i) => [
  ["toString", "valueOf", "constructor", "hasOwnProperty"][i] ?? "r" + i,
  {constructor: key, toString: [display, reordered, {...display, "钟": [null, false, true]}][i % 3]},
]));
add("object keys, typed values, Unicode, projection order",
  {...base, target: "valueOf", records, match: ["constructor"], project: ["toString"]}, ["constructor"]);
reject("inherited match", {...base, match: ["constructor"]});
reject("inherited projection", {...base, project: ["toString"]});
reject("inherited target", {...base, target: "valueOf"});
reject("unexpected prototype key", {...base, ["__proto__"]: {}});
reject("numeric row id", {...base, records: {t: {x: 0}, 1: {x: 1}}});
const alias = "a-_9".repeat(12);
const named = key => ({...base, target: key, match: [key], records: {[key]: {[key]: 1}}});
add("48-character identifiers", named(alias), [alias]);
for (const bad of [alias + "a", "站点", "t\n", "__proto__", "0x"]) reject(`id ${JSON.stringify(bad)}`, named(bad));

const fields = Array.from({length: 33}, (_, i) => "c" + i);
const wide = {...base, records: {t: Object.fromEntries(fields.map(k => [k, 0]))},
  match: fields.slice(0, 10), unique: subsets(fields.slice(0, 5)).slice(0, 16), project: fields.slice(0, 32)};
add("field limits", wide, wide.match);
reject("too many match fields", {...wide, match: fields.slice(0, 11)});
reject("too many unique keys", {...wide, unique: [...wide.unique, ["c5"]]});
reject("too many project fields", {...wide, project: fields});
const many = Object.fromEntries(Array.from({length: 4096}, (_, i) => ["r" + i, {x: i}]));
add("record limit", {...base, records: many, target: "r1000"}, ["x"]);
reject("too many records", {...base, records: {...many, t: {x: 4096}}});
for (const change of [{format: "unknown"}, {target: "missing"}, {match: []}, {match: ["x", "x"]},
  {unique: null}, {unique: []}, {unique: [["y"]]}, {unique: [["x"], ["x"]]}, {project: null},
  {project: []}, {records: {t: {x: 1}, other: {x: 1}}}]) {
  reject(JSON.stringify(change), {...base, ...change});
}
for (const omit of [[], ["x", "x"], ["missing"], "x"]) reject(`omit ${JSON.stringify(omit)}`, base, omit);

const raw = JSON.stringify(base);
const value = text => raw.replace('"x":0', () => '"x":' + text);
for (const text of ["null", "{}", "[]", "1.0", "1e0", "1E+4", "9007199254740992",
  "NaN", '"\\ud800"', '"\\udc00"']) reject(`value ${text}`, value(text));
reject("not JSON", raw.slice(0, -1));
reject("trailing document", raw + raw);
reject("top-level array", "[" + raw + "]");
reject("repeated top-level name", raw.replace('{"format"', '{"target":"t","format"'));
reject("escaped duplicate field", value('1,"\\u0078":0'));
reject("duplicate inside unused field", value('0,"p":{"a":1,"a":2}'));
reject("unpaired surrogate key", value('0,"\\ud800":2'));
add("signed zero", value("-0"));
// Generate padding locally in both runtimes to keep the pipe small.
const utf8 = value('"é"');
const padding = 8 * 1024 * 1024 - Buffer.byteLength(utf8);
add("exactly 8 MiB", utf8, null, true, padding);
add("one extra UTF-8 byte", utf8, null, false, padding + 1);
add("maximum depth", value('0,"p":' + "[".repeat(21) + "1" + "]".repeat(21)));
add("empty container at maximum depth", value('0,"p":' + "[".repeat(22) + "]".repeat(22)));
reject("too deeply nested", value('0,"p":' + "[".repeat(22) + "1" + "]".repeat(22)));

// Batch all calls through a single isolated interpreter. Fail if either
// implementation rejects a valid plan or accepts a negative control.
const expected = execFileSync(python ?? "python3", ["-I", "-B", "-c", `
import json, sys
sys.path.insert(0, "src")
from rowprobekit import InputError, loads
from rowprobekit.key_audit import key_document
for raw, omit, padding in json.load(sys.stdin.buffer):
    try:
        report = key_document(loads(raw + " " * padding), omit=omit)
    except InputError:
        report = None
    print(json.dumps(report, separators=(",", ":")))
`], {cwd: root, input: JSON.stringify(cases.map(({raw, omit, padding}) => [raw, omit, padding])),
  encoding: "utf8", maxBuffer: 64 * 1024 * 1024}).trimEnd().split("\n");
assert.equal(expected.length, cases.length);
const validationError = e => e.name === "Error" || e.name === "SyntaxError";
let valid = 0;
for (const [i, test] of cases.entries()) {
  const {label, omit} = test;
  const raw = test.raw + " ".repeat(test.padding);
  const report = JSON.parse(expected[i]);
  assert.equal(report !== null, test.valid, `Python: ${label}`);
  if (!test.valid && omit === null) {
    assert.throws(() => readKeyPlan(raw), validationError, label);
    continue;
  }
  if (!test.valid) {
    // Even an explicit override must validate the document's own selection.
    const plan = JSON.parse(raw);
    assert.throws(() => inspectKeys(plan, omit), validationError, label);
    continue;
  }
  let plan;
  assert.doesNotThrow(() => { plan = readKeyPlan(raw); }, label);
  const result = omit === null ? inspectKeys(plan) : inspectKeys(plan, omit);
  // Clone across VM realms so strict equality compares every field and array.
  assert.deepEqual(structuredClone(result.report), report, label);
  valid++;
}
console.log(`Python and JS agreed on ${valid} key audit reports and ${cases.length - valid} rejections.`);
