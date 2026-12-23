"""Replay the frozen synthetic reservation histories. Keep only verdicts, counts and aliases."""

from __future__ import annotations

import argparse
import hashlib
import json
from functools import partial
from pathlib import Path

from rowprobekit.history import HistoryTrial
from rowprobekit.history_report import cell_status

ROOT = Path(__file__).resolve().parent
MANIFEST = "7ee3364c9822fec87a84ce1ac9c8ba1394684d45a951e139a071d17acea77d93"
CODES = tuple(f"c{i:02d}" for i in range(1, 16))
# Taken directly from TASK.md. The reference shares no implementation with the candidates.
RESERVATIONS = {
    ("east", "p"): ("ready", 3, "east-p"),
    ("east", "q"): ("pending", 5, "east-q"),
    ("west", "p"): ("ready", 3, "west-p"),
    ("west", "q"): ("ready", 5, "west-q"),
}


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def verify_inputs():
    manifest = (ROOT / "frozen.json").read_bytes()
    check(hashlib.sha256(manifest).hexdigest() == MANIFEST, "Frozen manifest changed")
    for name, digest in json.loads(manifest).items():
        check(hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest, f"Changed input: {name}")


def reference():
    def lookup(request):
        if request["scope"] == "off":
            return {"status": "denied"}
        state, bay, key = RESERVATIONS[request["office"], request["ref"]]
        data = {"state": state}
        if request["scope"] == "desk":
            data["bay"] = bay
        return {"status": "ok", "data": data, "sources": [key]}

    return lookup


def capture(trial, name, factory, aliases, reset):
    """Count the actual service calls and check their order against the independent schedule."""
    seen = []

    def start():
        observed = []
        seen.append(observed)
        reader = None if reset else factory()

        def call(request):
            observed.append(aliases[frozenset(request.items())])
            return (factory() if reset else reader)(request)

        return call

    log = trial.capture(name, start)
    schedule = ((attempt, path) for attempt in (1, 2) for path in trial.paths)
    for (attempt, path), requests, run in zip(schedule, seen, log["runs"], strict=True):
        results = run["results"]
        check(run["attempt"] == attempt and tuple(run["path"]) == path, "Changed path order")
        check(requests == list(path[: len(results)]) and results, "Calls differ from the schedule")
        check(
            all(r["status"] != "unavailable" for r in results[:-1])
            and (len(results) == len(path) or results[-1]["status"] == "unavailable"),
            "Unexpected truncation",
        )
    return log, sum(map(len, seen))


def describe(report, scheduled, calls):
    """The first difference in execution order can be longer than the shortest observed prefix."""
    summary = report["summary"]
    control = summary["before"]
    check(
        control["calls"] == scheduled and not (control["all"]["fail"] or control["all"]["review"]),
        "Reference did not meet the frozen plan. Cannot score a candidate",
    )
    check(summary["after"]["calls"] == calls, "Reported candidate budget differs from actual calls")
    verdict = report["verdict"]
    row = {"verdict": verdict, "calls": calls, "first_length": None, "shortest": None}
    if verdict == "pass":
        return row

    reply_prefix = None
    for attempt in range(2):
        for path in report["paths"]:
            for length, cell in enumerate(path["after"][attempt], 1):
                if cell["reply"] in ("missing_call", "skipped") or cell_status(cell) == "pass":
                    continue
                if row["first_length"] is None:
                    row["first_length"] = length
                if cell_status(cell) != verdict:
                    continue
                prefix = path["path"][:length]
                if row["shortest"] is None or length < row["shortest"]["length"]:
                    row["shortest"] = {"length": length, "prefix": prefix, **cell}
                if cell["reply"] not in ("match", "denied") and (
                    reply_prefix is None or length < len(reply_prefix)
                ):
                    reply_prefix = prefix
    check(row["shortest"] is not None, "No observed evidence for this verdict")
    if reply_prefix is not None and reply_prefix != row["shortest"]["prefix"]:
        row["reply_prefix"] = reply_prefix
    return row


def measure(trial, build, aliases, *, reset=False, repeats=1, rescore=False):
    """Run both passes afresh for each repetition. Re-score the short logs in memory only."""
    versions = {}
    outputs = {}
    control_calls = 0
    scheduled = 2 * trial.calls_per_pass
    for _ in range(repeats):
        before, count = capture(trial, "control", reference, aliases, reset)
        check(count == scheduled, "Incomplete reference capture")
        control_calls += count
        for code in CODES:
            after, calls = capture(trial, code, partial(build, code), aliases, reset)
            row = describe(trial.assess(before, after), scheduled, calls)
            if code in versions:
                # Repeated deterministic cold controls must agree, even when they find a problem.
                previous = versions[code]
                check(row == {**previous, "calls": calls}, "Cold repetitions disagree")
                row["calls"] += previous["calls"]
            versions[code] = row
            if rescore:
                outputs[code] = describe(trial.assess(before, after, outputs_only=True), scheduled, calls)

    def group(rows, reuse=None):
        candidates = sum(row["calls"] for row in rows.values())
        return {
            "plan_sha256": trial.digest,
            "paths_per_pass": len(trial.paths) * repeats,
            "reset_each_call": reset or all(len(p) == 1 for p in trial.paths),
            "reuse": reuse,
            "calls": {
                "scheduled_per_version": scheduled * repeats,
                "control": control_calls,
                "candidates": candidates,
                "new_calls": 0 if reuse else control_calls + candidates,
            },
            "versions": rows,
        }

    if rescore:
        return group(versions), group(outputs, "short")
    return group(versions)


def score(versions, labels):
    def matching(expected, correct):
        return [
            code
            for code, row in versions.items()
            if labels[code] == expected and (row["verdict"] == expected) == correct
        ]

    return {
        "controls_passed": matching("pass", True),
        "controls_blocked": matching("pass", False),
        "faults_found": matching("fail", True),
        "faults_missed": matching("fail", False),
        "gaps_found": matching("review", True),
        "gaps_missed": matching("review", False),
    }


def study(quick=False):
    verify_inputs()
    from .service import build

    plan = json.loads((ROOT / "plan.json").read_bytes())
    aliases = {frozenset(s["request"].items()): s["id"] for s in plan["steps"]}
    exhaustive = {k: v for k, v in plan.items() if k != "paths"}

    def depth(n):
        return HistoryTrial({**exhaustive, "depth": n})

    cold, short = depth(1), HistoryTrial(plan)
    groups = {
        "cold": measure(cold, build, aliases),
        "cold_x3": measure(cold, build, aliases, repeats=3),
        "matched_reset": measure(short, build, aliases, reset=True),
    }
    groups["short"], groups["outputs_only"] = measure(short, build, aliases, rescore=True)
    if not quick:
        for n in (2, 3):
            groups[f"depth_{n}"] = measure(depth(n), build, aliases)

    # No label or saved example contributes to the schedules, expectations or measurements above.
    truth = json.loads((ROOT / "truth.json").read_bytes())
    check(set(truth) == set(CODES), "Unexpected candidate roster")
    labels = {code: truth[code]["verdict"] for code in CODES}
    for group in groups.values():
        group["summary"] = score(group["versions"], labels)
    return {"manifest_sha256": MANIFEST, "expected": labels, "groups": groups}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quick", action="store_true", help="Skip exhaustive depth 2 and depth 3")
    parser.add_argument("--check", action="store_true", help="Recompute and compare with results.json")
    args = parser.parse_args()
    result = study(args.quick)
    if not args.check:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    saved = json.loads((ROOT / "results.json").read_bytes())
    if args.quick:
        del saved["groups"]["depth_2"], saved["groups"]["depth_3"]
    check(result == saved, "Replay differs from recorded reservation results")
    for name, group in result["groups"].items():
        summary = group["summary"]
        print(
            f"{name}: controls blocked {len(summary['controls_blocked'])}/4, "
            f"faults found {len(summary['faults_found'])}/8, gaps found {len(summary['gaps_found'])}/3, "
            f"new calls {group['calls']['new_calls']}"
        )


if __name__ == "__main__":
    main()
