// Optional offline cross-check. Only the checked-in reader is executed as JS.
// All generated reports, including the negative controls, cross as JSON data.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";

const [option, python, ...extra] = process.argv.slice(2);
if (option !== undefined && (option !== "--python" || !python || extra.length)) {
  console.error("Usage: node scripts/check_report_reader.mjs [--python /path/to/python3]");
  process.exit(2);
}
const root = new URL("../", import.meta.url);
const reader = readFileSync(new URL("src/rowprobekit/templates/reader.js", root), "utf8");
const parse = runInNewContext(reader + "\nparseReport", {}, {filename: "reader.js"});
const samples = execFileSync(python ?? "python3", ["-I", "-B", "-c", `
import json, sys
sys.path[:0] = ["src", "tests"]
from rowprobekit import InputError
from rowprobekit.wire import validate_report
from test_report_consistency import contradictions, reader_examples

for i, report in enumerate(reader_examples()):
    validate_report(report)
    print(json.dumps([True, f"example {i}", report], separators=(",", ":")))
for label, report in contradictions():
    try:
        validate_report(report)
    except InputError:
        print(json.dumps([False, label, report], separators=(",", ":")))
    else:
        raise AssertionError(f"Python accepted {label}")
`], { cwd: root, encoding: "utf8", maxBuffer: 64 * 1024 * 1024 });

let valid = 0, invalid = 0;
for (const line of samples.trimEnd().split("\n")) {
  const [expected, label, report] = JSON.parse(line);
  const raw = JSON.stringify(report);
  if (expected) {
    assert.equal(JSON.stringify(parse(raw)), raw, label);
    valid++;
  } else {
    assert.throws(() => parse(raw), /Invalid structural report/, label);
    invalid++;
  }
}
assert.ok(valid && invalid, "Missing report examples");
console.log(`Python and JS agreed on ${valid} valid reports and ${invalid} contradictions.`);
