"""Post-hoc replay after the short plan missed c09. Both extensions use the same 15 versions."""

import argparse
import json

from rowprobekit import HistoryTrial, extend_history, history_coverage, load

from . import runner

# Fix the ref-only negative control before replaying either extension.
TARGET, CONTROL = "office", "ref"
BUDGET = 24  # Extra scheduled calls per pass of one build.


def _repeat_plan(trial, vary):
    family = history_coverage(trial, vary=vary)["families"]["repeat"]
    return {
        "total": family["total"],
        "scheduled": family["scheduled"],
        "unscheduled": family["total"] - family["scheduled"],
        "first_missing": family["missing"],
    }


def _summarize(trial, measured, short):
    versions = measured["versions"]
    original = short["versions"]
    calls = measured["calls"]
    added = trial.paths[short["paths_per_pass"] :]
    return {
        "plan_sha256": trial.digest,
        "paths_per_pass": len(trial.paths),
        "added_paths_per_pass": len(added),
        "added_calls_per_pass": sum(map(len, added)),
        "repeat_plan": {field: _repeat_plan(trial, field) for field in (TARGET, CONTROL)},
        "calls": calls,
        "extra_calls_vs_short": {k: calls[k] - short["calls"][k] for k in ("control", "candidates")},
        "calls_below_schedule": {
            code: row["calls"]
            for code, row in versions.items()
            if row["calls"] < calls["scheduled_per_version"]
        },
        "summary": {k: len(codes) for k, codes in measured["summary"].items()},
        "verdict_changes": {
            code: {"before": original[code]["verdict"], "after": row["verdict"]}
            for code, row in versions.items()
            if row["verdict"] != original[code]["verdict"]
        },
        "c09": versions["c09"],
    }


def run():
    runner.verify_inputs()
    from .service import build

    plan = load(runner.ROOT / "plan.json")
    aliases = {frozenset(step["request"].items()): step["id"] for step in plan["steps"]}
    short = HistoryTrial(plan)
    trials = {"short": short}
    for field in (TARGET, CONTROL):
        trials[field] = extend_history(short, family="repeat", vary=field, budget=BUDGET)
    measured = {name: runner.measure(trial, build, aliases) for name, trial in trials.items()}

    # Score only after all three fresh captures. No saved witness selects a path.
    labels = {code: row["verdict"] for code, row in load(runner.ROOT / "truth.json").items()}
    for group in measured.values():
        runner.check(group["versions"].keys() == labels.keys(), "Unexpected candidate roster")
        group["summary"] = runner.score(group["versions"], labels)
    archived = load(runner.ROOT / "results.json")["groups"]["short"]
    runner.check(measured["short"] == archived, "Original short replay differs from the archive")
    return {
        "scope": "post_hoc",
        "trigger": "The frozen short plan missed c09",
        "manifest_sha256": runner.MANIFEST,
        "versions": len(labels),
        "family": "repeat",
        "target": TARGET,
        "negative_control": CONTROL,
        "extra_budget_per_pass": BUDGET,
        "groups": {
            name: _summarize(trial, measured[name], measured["short"]) for name, trial in trials.items()
        },
    }


def verify(result):
    """Pin the counts independently of the code generating the schedules."""
    runner.check(
        (result["scope"], result["family"], result["target"], result["negative_control"])
        == ("post_hoc", "repeat", "office", "ref"),
        "Study design changed",
    )
    runner.check(result["versions"] == 15 and result["extra_budget_per_pass"] == 24, "Study size changed")
    groups = result["groups"]
    runner.check(groups.keys() == {"short", "office", "ref"}, "Unexpected conditions")
    for name, group in groups.items():
        extended = name != "short"
        hit = name == "office"
        runner.check(
            (group["paths_per_pass"], group["added_paths_per_pass"], group["added_calls_per_pass"])
            == ((28, 8, 24) if extended else (20, 0, 0)),
            f"{name} schedule changed",
        )
        for field in ("office", "ref"):
            plan = group["repeat_plan"][field]
            runner.check(
                (plan["total"], plan["scheduled"], plan["unscheduled"])
                == ((8, 8, 0) if name == field else (8, 0, 8)),
                f"{name} coverage changed for {field}",
            )
        calls = group["calls"]
        runner.check(
            (calls["scheduled_per_version"], calls["control"], calls["candidates"], calls["new_calls"])
            == ((120, 120, 1766, 1886) if extended else (72, 72, 1062, 1134))
            and group["calls_below_schedule"] == {"c08": 86 if extended else 54}
            and group["extra_calls_vs_short"]
            == {"control": 48 if extended else 0, "candidates": 704 if extended else 0},
            f"{name} actual costs changed",
        )
        runner.check(
            group["verdict_changes"] == ({"c09": {"before": "pass", "after": "fail"}} if hit else {})
            and group["c09"]["verdict"] == ("fail" if hit else "pass")
            and group["c09"]["first_length"] == (3 if hit else None)
            and group["summary"]
            == {
                "controls_passed": 4,
                "controls_blocked": 0,
                "faults_found": 8 if hit else 7,
                "faults_missed": 0 if hit else 1,
                "gaps_found": 3,
                "gaps_missed": 0,
            },
            f"{name} verdicts changed",
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Recompute and verify fixed counts")
    args = parser.parse_args()
    result = run()
    if args.check:
        verify(result)
        print("Post-hoc reservation replay verified (short, office, ref)")
    else:
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
