"""A held-apart fixture design exercise for a synthetic entitlement preview.

Run with PYTHONPATH=src python3 -B -m experiments.entitlements.replay.
The labels and their witnesses never enter the recorded schedule.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from copy import deepcopy
from pathlib import Path

from rowprobekit import bind_fixture, canonical, capture, compare, denied, loads, ok, validate
from rowprobekit.wire import validate_report

ROOT = Path(__file__).resolve().parent
FIELDS = ("subject", "app", "feature", "field", "action", "region")
LEVELS = ("base", "edited", "complete")
FILES = ("BRIEF.md", "PLAN.md", "plan.json", "DESIGN.md", "versions.py", "truth.json")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digests():
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in FILES}


def reference(rows, request, reviewer_active):
    """Index complete *tuples*. Do not join grants on the role name."""
    if not reviewer_active:
        return None

    def key(record):
        return tuple(record[field] for field in FIELDS)

    approved = {key(record) for record in rows.values() if record["active"]}
    return {"covered": key(request) in approved}


def verify_input(rows, request, reviewer_active):
    def strings(obj, names):
        return all(type(obj[name]) is str and obj[name] for name in names)

    check(type(reviewer_active) is bool, "Invalid reviewer state")
    check(isinstance(rows, dict), "Expected grants keyed by identifier")
    check(set(request) == set(FIELDS) and strings(request, FIELDS), "Invalid request")
    for key, record in rows.items():
        check(type(key) is str and key, "Invalid grant identifier")
        check(set(record) == {*FIELDS, "role", "active"}, "Invalid grant")
        check(strings(record, (*FIELDS, "role")) and type(record["active"]) is bool, "Invalid grant types")


def example(values, request, permitted, expected):
    verify_input(values, request, permitted)
    result = {"covered": expected} if permitted else None
    check(canonical(reference(values, request, permitted)) == canonical(result), "Unexpected plan label")
    return {"rows": values, "request": request, "reviewer_active": permitted, "expected": result}


def prepare(plan):
    check(isinstance(plan, list) and 1 <= len(plan) <= 6, "Base condition budget exceeded")
    cases = []
    schedule = {}
    for row in plan:
        check(set(row) == {"id", "rows", "request", "covered", "probes"}, "Unexpected case keys")
        name = row["id"]
        request, records, covered = row["request"], row["rows"], row["covered"]
        check(type(covered) is bool, "Invalid case expectation")
        schedule[name, "base"] = example(records, request, True, covered)
        case = {
            "id": name,
            "tool": "preview",
            "args": request,
            "expect": {"covered": covered},
            "probes": [],
        }
        for edit in row["probes"]:
            check(set(edit) == {"id", "kind", "rows"}, "Unexpected probe keys")
            kind = edit["kind"]
            probe = {"id": edit["id"], "kind": kind}
            expected = not covered if kind == "responsive" else covered
            if kind == "responsive":
                probe["expect"] = {"covered": expected}
            if kind == "deny":
                check(list(records.items()) == list(edit["rows"].items()), "Denial changed the grant table")
            else:
                check(list(records.items()) != list(edit["rows"].items()), "No change to the grant table")
            schedule[name, probe["id"]] = example(edit["rows"], request, kind != "deny", expected)
            case["probes"].append(probe)
        cases.append(case)
    spec = bind_fixture({"format": "rowprobekit/v1", "name": "entitlement-review", "cases": cases}, plan)
    check(
        len(schedule) <= 24 and any(not v["reviewer_active"] for v in schedule.values()), "Invalid schedule"
    )
    return spec, schedule


def invoke(fn, rows, request, reviewer_active):
    snapshot, args = deepcopy(rows), deepcopy(request)
    result = fn(snapshot, args, reviewer_active)
    check(list(snapshot.items()) == list(rows.items()) and args == request, "Implementation mutated input")
    check(
        result is None
        or type(result) is dict
        and set(result) == {"covered"}
        and type(result["covered"]) is bool,
        "The exercise only permits a Boolean response or a business denial",
    )
    return result


def record(spec, schedule, name, fn):
    def observe(case, probe, tool, args):
        cell = schedule[case, probe]
        check(tool == "preview" and args == cell["request"], "The request changed during recording")
        response = invoke(fn, cell["rows"], args, cell["reviewer_active"])
        return denied() if response is None else ok(response)

    return capture(spec, name, observe)


def by_hand(run, schedule):
    """Use only the written expectations and the observable business response."""
    seen = {}
    hits = {level: [] for level in LEVELS}
    for entry in run["events"]:
        key = entry["case"], entry["probe"]
        result = entry["result"]
        check(result["status"] in {"denied", "ok"}, "Review required. Do not score unavailable results")
        value = result["data"] if result["status"] == "ok" else None
        if key in seen:
            check(seen[key] == value, "Review required. Do not score nondeterministic results")
        else:
            seen[key] = value
            if value != schedule[key]["expected"]:
                start = 0 if key[1] == "base" else 1 if schedule[key]["reviewer_active"] else 2
                for level in LEVELS[start:]:
                    hits[level].append(key)
    check(len(seen) == len(schedule) and len(run["events"]) == 2 * len(schedule), "Review missing calls")
    return hits


def evaluate(plan, variants):
    spec, schedule = prepare(plan)
    old = record(spec, schedule, "reference", reference)
    check(not by_hand(old, schedule)["complete"], "Reference differs from design")
    reports, observed = {}, {}
    for key, fn in sorted(variants.items()):
        current = record(spec, schedule, key, fn)
        manual = by_hand(current, schedule)
        doc = compare(spec, old, current)
        validate_report(doc)
        caught = [
            (c["id"], world["id"])
            for c in doc["cases"]
            for world in c["after"]["worlds"]
            if world["verdict"] == "fail"
        ]
        check(not any(c["after"]["incomplete"] for c in doc["cases"]), "Review required before scoring")
        check(caught == manual["complete"], "Handwritten assertions and recorded outcomes disagree")
        reports[key] = doc
        observed[key] = {
            "flagged": {level: bool(hits) for level, hits in manual.items()},
            "conditions_failed": len(caught),
            "first": None if not caught else list(caught[0]),
        }
    return spec, schedule, reports, observed


def equivalent_input(a, b):
    return (
        a["reviewer_active"] == b["reviewer_active"]
        and a["request"] == b["request"]
        and list(a["rows"].items()) == list(b["rows"].items())
    )


def score(variants, observed, labels, schedule):
    ids = {f"v{i:02d}" for i in range(1, 11)}
    check(set(observed) == set(variants) == set(labels) == ids, "Unexpected roster")
    counts = Counter(line["kind"] for line in labels.values())
    check(counts == {"fault": 8, "control": 2}, "Unexpected group sizes")
    overlap = []
    for key, entry in labels.items():
        check(set(entry) == {"kind", "reason", "witness"} and entry["reason"], "Missing rationale")
        witness = entry["witness"]
        if entry["kind"] == "fault":
            check(set(witness) == {"request", "rows", "reviewer_active"}, "Invalid witness")
            verify_input(**witness)
            check(
                invoke(variants[key], **witness) != reference(**witness), "A witness did not show its fault"
            )
            if any(equivalent_input(witness, cell) for cell in schedule.values()):
                overlap.append(key)
        else:
            check(witness is None, "Unexpected witness for control")
    groups = {}
    for level in LEVELS:
        groups[level] = {
            label: [
                key
                for key in sorted(ids)
                if labels[key]["kind"] == label and observed[key]["flagged"][level]
            ]
            for label in ("fault", "control")
        }
    return groups, sorted(overlap)


def experiment():
    from .versions import VARIANTS

    plan = loads(b'{"plan":' + (ROOT / "plan.json").read_bytes() + b"}")["plan"]
    spec, schedule, reports, observed = evaluate(plan, VARIANTS)
    # Join the labels only after every candidate has a decision. Witnesses
    # are for label checks, never a source of schedule entries or expectations.
    labels = loads((ROOT / "truth.json").read_bytes())
    groups, overlap = score(VARIANTS, observed, labels, schedule)
    hashes = digests()
    check(hashes == loads((ROOT / "frozen.json").read_bytes()), "The frozen exercise files have changed")
    conditions = Counter(["base"] * len(plan) + [p["kind"] for x in plan for p in x["probes"]])
    summary = {
        "conditions": dict(conditions),
        "versions": len(VARIANTS),
        "calls_per_build": len(schedule) * 2,
        "recorded_calls": len(schedule) * 2 * (1 + len(VARIANTS)),
        "label_witnesses": sum(x["kind"] == "fault" for x in labels.values()),
        "witnesses_repeated_in_schedule": overlap,
        "contract_sha256": validate(spec),
        "scores": groups,
        "observations": observed,
    }
    return summary, reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify the original scores and file digests.")
    parser.add_argument("--json", action="store_true", help="Print the complete, value-free summary.")
    parser.add_argument("--version-id", choices=[f"v{i:02d}" for i in range(1, 11)])
    parser.add_argument("--out", type=Path, help="Write one version report. Requires --version-id.")
    args = parser.parse_args()
    if args.out and not args.version_id:
        parser.error("--out requires --version-id")
    summary, reports = experiment()
    if args.check:
        check(summary == loads((ROOT / "results.json").read_bytes()), "Replayed results differ")
    if args.out:
        from rowprobekit import save_report

        save_report(reports[args.version_id], args.out)
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print("Scheduled calls:", summary["recorded_calls"])
        for level, groups in summary["scores"].items():
            print(
                f"{level:10}  faults {len(groups['fault'])}/8  controls flagged {len(groups['control'])}/2"
            )
        if args.version_id:
            doc = reports[args.version_id]
            print(args.version_id, doc["verdict"], summary["observations"][args.version_id])
        print("This command verifies a study. Use the individual report for a release decision.")


if __name__ == "__main__":
    main()
