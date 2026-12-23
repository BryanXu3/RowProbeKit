// Offline parity check for report-v3. Python generates only synthetic cases.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";

const [option, python, ...extra] = process.argv.slice(2);
if (option !== undefined && (option !== "--python" || !python || extra.length)) {
  console.error("Usage: node scripts/check_fetch_reader.mjs [--python /path/to/python3]");
  process.exit(2);
}
const root = new URL("../", import.meta.url);
const reader = readFileSync(new URL("src/rowprobekit/templates/reader.js", root), "utf8");
const parse = runInNewContext(reader + "\nparseReport", {}, {filename: "reader.js"});
const samples = execFileSync(python ?? "python3", ["-I", "-B", "-c", `
import json, sys
from copy import deepcopy
from itertools import product
sys.path.insert(0, "src")
from rowprobekit import InputError, capture, compare, denied, observed, ok, unavailable
from rowprobekit.wire import validate_report

def emit(label, report, valid=True):
    try:
        validate_report(report)
    except InputError:
        if valid:
            raise
    else:
        if not valid:
            raise AssertionError(f"Python accepted {label}")
    print(json.dumps([valid, label, report], separators=(",", ":")))

rows = ["rowA", "rowB"]
tracked = {
    "id": "tracked", "tool": "lookup", "args": {}, "expect": {"n": 1},
    "sources": rows, "track_fetches": True,
    "probes": [
        {"id": "same", "kind": "invariant"},
        {"id": "edit", "kind": "responsive", "expect": {"n": 2}},
        {"id": "stop", "kind": "deny", "expect_no_rows": True},
    ],
}
spec = {"format": "rowprobekit/v1", "name": "reader", "cases": [tracked]}

def handler(case, probe, *_):
    data = {"n": 2 if probe == "edit" else 1}
    if case == "legacy":
        return denied([]) if probe == "stop" else ok(data, rows)
    if case == "plain":
        return ok(data)
    return observed(denied(), []) if probe == "stop" else observed(ok(data), rows)

before = capture(spec, "old", handler)
after = capture(spec, "new", handler)

def sample(probe, pair):
    run = deepcopy(after)
    for event in run["events"]:
        if event["probe"] == probe:
            event["result"] = pair[event["attempt"] - 1]
    run["events"] = [e for e in run["events"] if e["result"] is not None]
    return compare(spec, before, run)

# A missing call, a status without an observer, and measured zero are distinct.
outcomes = [None]
for result in (ok({"n": 1}), ok({"n": 2}), ok({"extra": 3}), denied(), unavailable()):
    outcomes.append(result)
    for log in ([], rows, rows + ["rowA"], [None], ["rowA", None], ["rowX", None]):
        outcomes.append(observed(result, log))
    outcomes.append(observed(result, ["rowA"], complete=False))
    outcomes.append(observed(result, ["rowX"], complete=False))
for probe in ("base", "same", "edit", "stop"):
    for i, pair in enumerate(product(outcomes, repeat=2)):
        emit(f"{probe} pair {i}", sample(probe, pair))
emit("maximum repeated count", sample("base", [observed(ok({"n": 1}), rows * 32768), None]))

def clean(cases):
    suite = dict(spec, cases=cases)
    return compare(suite, capture(suite, "old", handler), capture(suite, "new", handler))

legacy = dict(tracked, id="legacy")
del legacy["track_fetches"]
plain = dict(legacy, id="plain", probes=legacy["probes"][:2])
del plain["sources"]
emit("no denials", clean([dict(tracked, probes=tracked["probes"][:2])]))
emit("minimum expected rows", clean([dict(tracked, sources=["rowA"])]))
emit("maximum expected rows", clean([dict(tracked, sources=[f"r{i}" for i in range(65536)])]))
mixed = clean([tracked, legacy, plain])
emit("mixed generations", mixed)
old = clean([legacy, plain])
old["format"] = "rowprobekit/report-v3"
emit("no tracked case", old, False)

# Keep business results and findings intact to isolate inconsistent fetch evidence.
def reject(label, edit, original=mixed):
    report = deepcopy(original)
    case = report["cases"][0]
    base = case["after"]["worlds"][0]
    edit(report, case, base, base["fetches"][0])
    emit(label, report, False)

reject("downgrade", lambda r, c, w, s: r.update(format="rowprobekit/report-v2"))
reject("missing baseline evidence", lambda r, c, w, s: c["before"]["worlds"][1].pop("fetches"))
reject("extra evidence", lambda r, c, w, s: r["cases"][1]["after"]["worlds"][0].update(fetches=w["fetches"]))
reject("untraced", lambda r, c, w, s: c.update(requires_sources=False))
reject("missing refusal policy", lambda r, c, w, s: c["after"]["worlds"][-1].pop("expect_no_rows"))
for n in (0, True, None, "2", 3, 65537):
    reject(f"expected rows {n}", lambda r, c, w, s: c.update(expected_rows=n))
for slots in (None, [], [None], [None, None], [None] * 3, [{"status": "ok"}] * 2, [True, {}]):
    reject(f"slots {slots}", lambda r, c, w, s: w.update(fetches=slots))
for change in (dict(count=65537), dict(count=True), dict(count=-1), dict(count=1),
               dict(unknown=3), dict(matched=3, count=3), dict(matched=0),
               dict(matched=1, other=1), dict(complete=1), dict(complete=False),
               dict(other=False), dict(unknown="0"), dict(matched=None), dict(status="unknown"),
               dict(keys=rows), dict(status="denied"), dict(status="unavailable")):
    reject(f"slot {change}", lambda r, c, w, s: s.update(change))
reject("missing field", lambda r, c, w, s: s.pop("other"))
reject("inconsistent source", lambda r, c, w, s: w.update(source="different"))
reject("stale totals", lambda r, c, w, s: r["summary"]["evidence"]["after"]["rows"].update(match=0))
timeout = sample("base", [observed(unavailable(), rows), None])
reject("lost timeout", lambda r, c, w, s: s.update(status="ok"), timeout)
reject("extra call", lambda r, c, w, s: w.update(fetches=[s, s]), timeout)
unstable = sample("base", [observed(denied(), rows), observed(ok({"n": 1}), rows)])
reject("unstable refusals", lambda r, c, w, s: w["fetches"][1].update(status="denied"), unstable)
reject("lost denial", lambda r, c, w, s: s.update(status="ok"), unstable)
partial = sample("base", [observed(ok({"n": 9}), rows), observed(unavailable(), rows)])
reject("no value observed", lambda r, c, w, s: s.update(status="unavailable"), partial)
both = sample("base", [observed(unavailable(), ["rowX", None]), None])
reject("missing identity resolved", lambda r, c, w, s: s.update(unknown=0, matched=1), both)
reject("forbidden row removed", lambda r, c, w, s: s.update(other=0, matched=1), both)
`], {cwd: root, encoding: "utf8", maxBuffer: 64 * 1024 * 1024});

let valid = 0, invalid = 0;
for (const line of samples.trimEnd().split("\n")) {
  const [expected, label, report] = JSON.parse(line);
  const raw = JSON.stringify(report);
  if (expected) {
    assert.equal(report.format, "rowprobekit/report-v3", label);
    assert.doesNotMatch(raw, /"row[ABX]"/, label);
    assert.equal(JSON.stringify(parse(raw)), raw, label);
    valid++;
  } else {
    assert.throws(() => parse(raw), /Invalid structural report/, label);
    invalid++;
  }
}
assert.ok(valid && invalid, "Missing report examples");
console.log(`Python and JS agreed on ${valid} valid v3 reports and ${invalid} contradictions.`);
