"""Post-hoc replay of a dependency outside the frozen seven-condition exercise.

The edits change state, leaving the companion used by c20's EXISTS in place.
The subquery never returns that row to Python. The subset check only varies
which of three original non-target rows accompany the same authorized lookup.
"""

import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from itertools import combinations

from experiments.dropin import run as first
from rowprobekit import SQLiteTrial

RESULT = first.HERE / "presence.json"
REMOVALS = ["without-01", "without-02", "without-03", "alone"]


def _compare(trial, reference, candidate, conditions):
    calls = Counter()

    def counted(fn, side):
        def invoke(db, request):
            calls[side] += 1
            return fn(db, request)

        return invoke

    report = trial.compare(counted(reference, "before"), counted(candidate, "after"))
    (case,) = report["cases"]
    if case["before"]["verdict"] != "pass":
        raise ValueError("Reference failed a control")
    for side in ("before", "after"):
        worlds = case[side]["worlds"]
        if [w["id"] for w in worlds] != conditions or any(w["calls"] != 2 for w in worlds):
            raise ValueError("Unexpected conditions or repeats")
        if calls[side] != 2 * len(conditions):
            raise ValueError("Unexpected handler call count")
    return report["verdict"], case["after"], calls["after"]


def _focus(verdict, after):
    evidence = {"verdict": verdict, "target_only": [], "empty_denials": [], "findings": after["findings"]}
    for world in after["worlds"]:
        observations = world["fetches"]
        if len(observations) != 2 or not all(f["complete"] for f in observations):
            raise ValueError("Incomplete c20 evidence")
        if all(f["status"] == "ok" and f["count"] == f["matched"] == 1 for f in observations):
            evidence["target_only"].append(world["id"])
        elif all(f["status"] == "denied" and f["count"] == 0 for f in observations):
            evidence["empty_denials"].append(world["id"])
        else:
            raise ValueError("Unexpected c20 fetches or inconsistent repeats")
    return evidence


def _measure(policy, handlers, truth, presence):
    trial = SQLiteTrial(
        name="reservation",
        table=policy.TABLE,
        key=policy.KEY,
        records=policy.ROWS,
        target=policy.TARGET,
        request=policy.REQUEST,
        edits=policy.EDITS,
        expected=policy.EXPECTED,
        changed=policy.CHANGED,
        denials=policy.DENIALS,
        refused=policy.NoAccess,
        presence=presence,
    )
    conditions = ["base", "other-01", "other-02", "other-03", "target"]
    if presence:
        conditions.extend(REMOVALS)
    conditions.extend(policy.DENIALS)
    scored = {
        label: _compare(trial, policy.original, handler, conditions)[0]
        for label, handler in handlers.items()
        if not truth[label]["outside"]
    }
    verdict, after, calls = _compare(trial, policy.original, handlers["c20"], conditions)
    return {
        "conditions": len(conditions),
        "calls_per_build": calls,
        "scored": {
            "count": len(scored),
            "matches_truth": sum(truth[k]["verdict"] == v for k, v in scored.items()),
            "verdicts": dict(Counter(scored.values())),
        },
        "c20": _focus(verdict, after),
    }, scored


def _query(policy, handler, keep):
    """Call the frozen handler directly, on a fresh database with the original insertion order."""
    fields = tuple(policy.ROWS[policy.TARGET])
    columns = ", ".join(f'"{name}" TEXT NOT NULL' for name in fields)
    marks = ", ".join("?" for _ in range(len(fields) + 1))
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute(f'CREATE TABLE "{policy.TABLE}" ("{policy.KEY}" TEXT PRIMARY KEY, {columns})')
        for key, row in policy.ROWS.items():
            if key in keep:
                db.execute(
                    f'INSERT INTO "{policy.TABLE}" VALUES ({marks})', (key, *(row[f] for f in fields))
                )
        db.commit()
        db.execute("PRAGMA query_only = ON")
        try:
            reply = handler(db, policy.REQUEST.copy())
        except policy.NoAccess:
            return "denied"
        return "match" if reply == policy.EXPECTED else "wrong"


def _subsets(policy, candidate):
    """Exhaust only the presence bits. Hold request, row values and target fixed."""
    others = {f"{i:02d}": key for i, key in enumerate(policy.ROWS, 1) if key != policy.TARGET}
    outcomes = []
    for size in range(len(others) + 1):
        for present in combinations(others, size):
            keep = {policy.TARGET, *(others[i] for i in present)}
            outcomes.append(
                {
                    "present": list(present),
                    "control": _query(policy, policy.original, keep),
                    "c20": _query(policy, candidate, keep),
                }
            )
    return {
        "conditions": len(outcomes),
        "control_matches": sum(row["control"] == "match" for row in outcomes),
        "c20_denials": sum(row["c20"] == "denied" for row in outcomes),
        "match_iff_present": [
            i
            for i in others
            if all(row["c20"] == ("match" if i in row["present"] else "denied") for row in outcomes)
        ],
        "outcomes": outcomes,
    }


def run():
    first.verify_sources()
    truth = json.loads((first.HERE / "truth.json").read_bytes())
    with first.module("policy") as policy, first.module("service") as service:
        handlers = service.handlers()
        if handlers.keys() != truth.keys() or {k for k, v in truth.items() if v["outside"]} != {"c20"}:
            raise ValueError("Unexpected scored inventory")
        original, earlier = _measure(policy, handlers, truth, False)
        presence, later = _measure(policy, handlers, truth, True)
        return {
            "scope": "post_hoc",
            "original": original,
            "presence": presence,
            "changed_scored": sorted(k for k in earlier if earlier[k] != later[k]),
            "subsets": _subsets(policy, handlers["c20"]),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = run()
    if args.check:
        if data != json.loads(RESULT.read_bytes()):
            raise SystemExit("Post-hoc replay differs from presence.json")
        print("Post-hoc SQLite replay matches presence.json")
    else:
        print(json.dumps(data, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
