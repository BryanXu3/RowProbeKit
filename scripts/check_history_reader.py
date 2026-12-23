"""Offline parity check for the history reader. Requires Python 3.11+ and Node.js."""

import json
import subprocess
import sys
from copy import deepcopy
from itertools import islice, product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from rowprobekit import (  # noqa: E402
    HistoryTrial,
    InputError,
    denied,
    history_coverage,
    loads,
    ok,
    unavailable,
    validate_history,
)
from rowprobekit.history_demo import METHODS, expense_factory, expense_plan  # noqa: E402
from rowprobekit.history_report import build_report  # noqa: E402
from rowprobekit.spec import LIMIT  # noqa: E402

# Execute only the two checked-in scripts. Even malformed samples cross stdin as data.
NODE = """
const {readFileSync} = require("node:fs");
const {runInNewContext} = require("node:vm");
const source = ["history-reader.js", "reader.js"].map(name =>
  readFileSync("src/rowprobekit/templates/" + name, "utf8")).join("\\n");
const {assertHistory, parseHistory, prefixCoverage} = runInNewContext(
  source + "\\n({assertHistory, parseHistory, prefixCoverage})", {TextEncoder}
);
function accepts(fn, input) {
  let result;
  try {
    result = fn(input);
  } catch (err) {
    if (err.message !== "Invalid history report") throw new Error("Unexpected reader error");
    return false;
  }
  if (fn === assertHistory && result !== input) throw new Error("Replaced history object");
  if (fn === parseHistory && JSON.stringify(result) !== JSON.stringify(JSON.parse(input)))
    throw new Error("Changed history data");
  return true;
}
const samples = JSON.parse(readFileSync(0, "utf8"));
const results = samples.map(([text, structured, prefixes]) => {
  const accepted = accepts(parseHistory, text);
  if (accepted && JSON.stringify(prefixCoverage(JSON.parse(text))) !== JSON.stringify(prefixes))
    throw new Error("Prefix inventory differs from Python");
  if (structured) {
    const value = JSON.parse(text), original = JSON.stringify(value);
    if (accepts(assertHistory, value) !== accepted) throw new Error("Object and text checks disagree");
    if (JSON.stringify(value) !== original) throw new Error("Mutated input");
  }
  return accepted;
});
if (accepts(parseHistory, [samples[0][0]])) throw new Error("Coerced non-string input");
for (const key of ["suite", "0"]) {
  const data = JSON.parse(samples[0][0]);
  Object.defineProperty(key === "suite" ? data : data.steps, key, {
    get() { throw new Error("Invoked an accessor"); }
  });
  if (accepts(assertHistory, data)) throw new Error("Accepted an accessor");
}
process.stdout.write(JSON.stringify(results));
"""


def boundaries():
    # Keep every summary and decision correct, even for the out-of-budget schedules.
    ids = ("constructor", "toString", "x" * 48, *(f"s{i}" for i in range(29)))
    cold = tuple((name,) for name in ids)
    short = tuple(islice(product(ids, repeat=3), 2000))
    long = tuple((name,) * 7 for name in ids[:16])

    def receipt(paths, labels=ids):
        plan = {"name": "bounds", "steps": [{"id": name} for name in labels]}
        return build_report(plan, "0" * 64, paths, ("old", "new"), ({}, {}), False)

    yield "one step", True, receipt(cold[:1], ids[:1])
    yield "length 8", True, receipt(cold + (ids[:8],))
    yield "length 9", False, receipt(cold + (ids[:9],))
    yield "33 steps", False, receipt(cold + (("more",),), (*ids, "more"))
    yield "2048 paths and 6144 calls", True, receipt(cold + short + long)
    yield "2049 paths", False, receipt(cold + short + long[:-1] + (ids[:2], ids[1:3]))
    yield "6145 calls", False, receipt(cold + short + long[:-1] + (ids[:8],))


def mutations(report):
    first = ("paths", 0, "before", 0, 0)
    for fields in ((), ("steps", 0), ("paths", 0), first, ("summary",), ("summary", "after", "cold")):
        bad = deepcopy(report)
        target = bad
        for key in fields:
            target = target[key]
        target["__proto__"] = {"private": True}
        yield f"extra key at {fields}", False, bad
        del target["__proto__"]
        target.pop(next(iter(target)))
        yield f"missing key at {fields}", False, bad

    paths = report["paths"]
    changes = [
        (("format",), "rowprobekit/history-log-v1"),
        (("plan_sha256",), "F" * 64),
        (("plan_sha256",), "0" * 63),
        (("suite",), "x" * 49),
        (("suite",), "x\n"),
        (("suite",), ["suite"]),
        (("after",), report["before"]),
        (("outputs_only",), 0),
        (("outputs_only",), True),
        (("steps",), []),
        (("steps", 0, "kind"), "write"),
        (("steps", 0, "trace"), 1),
        (("steps", 1, "id"), "north"),
        (("steps", 3, "trace"), True),
        (("paths",), paths[:4]),
        (("paths",), [paths[1], paths[0], *paths[2:]]),
        (("paths", 5, "path"), ["north", "unknown"]),
        (("paths", 5, "path"), ["north"]),
        (("paths", 5, "path"), paths[6]["path"]),
        (("paths", 0, "before"), paths[0]["before"][:1]),
        (("paths", 0, "after", 1), []),
        ((*first, "origin"), "off"),
        (first, {"reply": "denied", "origin": "off"}),
        ((*first, "reply"), "unknown"),
        (("paths", 3, "after", 1, 0, "reply"), "match"),
        (("paths", 5, "before", 0, 1), {"reply": "skipped", "origin": "off"}),
        (("paths", 5, "after", 0, 0), {"reply": "unavailable", "origin": "off"}),
        (("paths", 0, "gate"), "review"),
        (("verdict",), "fail"),
        (("summary", "paths"), 0),
        (("summary", "scheduled"), 1),
        (("summary", "after", "calls"), 0),
        (("summary", "before", "cold", "fail"), False),
        (("summary", "before", "all", "pass"), "11"),
    ]
    for index, (fields, value) in enumerate(changes):
        bad = deepcopy(report)
        target = bad
        for key in fields[:-1]:
            target = target[key]
        target[fields[-1]] = value
        yield f"mutation {index} at {fields}", False, bad


def samples():
    trial = HistoryTrial(expense_plan())
    control = expense_factory("control")
    for method, outputs_only in product(METHODS, (False, True)):
        report = trial.compare(control, expense_factory(method), outputs_only=outputs_only)
        yield f"{method} outputs_only={outputs_only}", True, report
    yield "known failure fixed", True, trial.compare(expense_factory("late"), control)
    mixed = trial.plan
    del mixed["steps"][0]["sources"]
    yield "read without origin policy", True, HistoryTrial(mixed).compare(control, control)
    before, after = trial.capture("old", control), trial.capture("new", control)
    clean = trial.assess(before, after)
    yield "private log", False, before
    yield "private plan", False, trial.plan
    for i, outcome in enumerate((ok({}), ok({"other": 0}), ok({"state": "new", "total": 1}), denied())):
        changed = deepcopy(before)
        changed["runs"][0]["results"] = [outcome]
        yield f"reference discrepancy {i}", True, trial.assess(changed, after)
        yield f"candidate discrepancy {i}", True, trial.assess(before, dict(changed, build="new"))
    after["runs"][5]["results"] = [unavailable()]
    after["runs"][6]["results"] = []
    after["runs"].pop()
    interrupted = trial.assess(before, after)
    yield "interrupted and lost runs", True, interrupted
    yield "reference gaps", True, trial.assess(after, before)
    # Both replacements leave all call counts, path decisions and totals intact.
    for i, tag in enumerate(("skipped", "missing_call")):
        bad = deepcopy(interrupted)
        bad["paths"][6]["after"][0][i]["reply"] = tag
        yield f"inconsistent suffix {i}", False, bad
    yield from mutations(clean)
    yield from boundaries()

    text = json.dumps(clean, separators=(",", ":"))
    yield "8 MiB", True, text.ljust(LIMIT)
    yield "over 8 MiB", False, text.ljust(LIMIT + 1)
    yield "escaped valid key", True, text.replace('"reply"', r'"r\u0065ply"', 1)
    yield "duplicate root", False, '{"suite":"private",' + text[1:]
    yield "duplicate nested", False, text.replace('"reply"', r'"r\u0065ply":null,"reply"', 1)
    for token in ("0.0", "0e0", "-0E+2", "NaN", "Infinity", "9007199254740992", "-0"):
        yield f"numeric {token}", token == "-0", text.replace('"fail":0', f'"fail":{token}', 1)
    for i, value in enumerate((r"\ud800", r"\udfff", "\ud800", "\udfff", "北")):
        yield f"invalid string {i}", False, text.replace("expenses", value)
    yield "deep input", False, "[" * 25 + text + "]" * 25
    yield "BOM", False, "\ufeff" + text
    yield "invalid syntax", False, '{"private":"do not echo",}'
    yield "trailing input", False, text + "{}"


def main():
    payload, expected = [], []
    for label, valid, sample in samples():
        structured = not isinstance(sample, str)
        text = json.dumps(sample, separators=(",", ":")) if structured else sample
        try:
            validate_history(loads(text))
        except InputError:
            accepted = False
        else:
            accepted = True
        if accepted != valid:
            raise AssertionError(f"Unexpected Python verdict for {label}")
        expected.append((label, accepted))
        payload.append((text, structured, history_coverage(loads(text))["families"] if accepted else None))

    result = subprocess.run(
        ["node", "-e", NODE],
        cwd=ROOT,
        input=json.dumps(payload).encode("ascii"),
        stdout=subprocess.PIPE,
        check=True,
        timeout=60,
    )
    actual = json.loads(result.stdout)
    for (label, accepted), verdict in zip(expected, actual, strict=True):
        if verdict is not accepted:
            raise AssertionError(f"Python and JavaScript disagree on {label}")
    print(f"History readers agreed on {sum(actual)} valid and {len(actual) - sum(actual)} invalid inputs.")


if __name__ == "__main__":
    main()
