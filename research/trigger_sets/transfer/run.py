"""Choose regressions on one order fixture, then test them on every other fixture."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from itertools import groupby
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))

from integrations.oscar_orders.adapter import adapt, make_trial
from integrations.oscar_orders.business import CODES, factory
from research.session_boundaries.design import MENU, designs
from research.trigger_sets.audit import INPUTS, Orders, check, oracle
from research.trigger_sets.run import encoded, replay
from research.trigger_sets.transfer.oracle import verify
from rowprobekit import HistoryTrial
from rowprobekit.engine import worst
from rowprobekit.history_report import cell_status

SNAPSHOT = Path(__file__).resolve().with_name("results.json")
BATCH_SIZE = 512
COLD = tuple((alias,) for alias in MENU)
POLICIES = ("original", "shortest", "minimal", "combined", "focused_trial", "minimal_trial")
EXAMPLE = ("v05", "v01", ("A1D", "A2F", "A1D", "B1D", "A1D", "B1F", "A1F"))
Word = tuple[str, ...]


class Choice(NamedTuple):
    train: str
    full: Word
    at: int
    shortest: Word
    minima: tuple[Word, ...]


def choose(orders, train: str, session: Word) -> Choice | None:
    """The selection interface has no held-out handler, verdict or comparison budget."""
    source = oracle(orders, train, session)
    if source["state"] != "fail":
        return None
    # Preserve the ordered position-mask enumeration, including its shortest tie break.
    minima = tuple(word for word in source["outcomes"] if word in source["minimal"])
    return Choice(train, session, len(source["prefix"]), source["shrink"], minima)


def discover(orders) -> tuple[Choice, ...]:
    sessions = sorted({p for _, _, suite, _ in designs() for p in suite})
    check(len(sessions) == 1024 and {len(p) for p in sessions} == {7, 8}, "Session domain changed")
    return tuple(
        choice for code in CODES for path in sessions if (choice := choose(orders, code, path)) is not None
    )


def schedule(words, *, projected=False):
    controls = tuple(p for p in COLD if any(p[0] in w for w in words)) if projected else COLD
    return controls + tuple(dict.fromkeys(w for w in words if len(w) > 1))


def plans(choice):
    return {
        "original": schedule((choice.full,)),
        "shortest": schedule((choice.shortest,)),
        "minimal": schedule(choice.minima),
        "combined": schedule((choice.full, *choice.minima)),
        "focused_trial": schedule((choice.shortest,), projected=True),
        "minimal_trial": schedule(choice.minima, projected=True),
    }


def trial_for(orders, paths):
    plan = make_trial(orders.pair).plan
    keep = {word[0] for word in paths if len(word) == 1}
    plan["steps"] = [step for step in plan["steps"] if step["id"] in keep]
    plan["paths"] = [list(word) for word in paths if len(word) > 1]
    return HistoryTrial(plan)


def check_choice(orders, choice):
    """Spot-check discovery and private regression plans against the public APIs."""
    result, legacy = replay(orders, choice.train, choice.full)
    expected = plans(choice)
    trial = trial_for(orders, expected["original"])
    check(result.complete and result.prefix == choice.full[: choice.at], "Training anchor changed")
    check(result.minimal == choice.minima and legacy.sequence == choice.shortest, "Selection changed")
    check(legacy.focused_trial(trial).paths == expected["focused_trial"], "Focused plan changed")
    check(result.minimal_trial(trial).paths == expected["minimal_trial"], "Minimal plan changed")
    check(result.regression_trial(trial).paths == expected["combined"], "Regression plan changed")


def compare(orders, held, paths):
    trial = trial_for(orders, paths)
    report = trial.compare(
        adapt(factory("reference", orders.lookup)), adapt(factory(held, orders.lookup)), after=held
    )
    calls = sum(report["summary"][side]["calls"] for side in ("before", "after"))
    check(calls == 4 * sum(map(len, paths)), "Unexpected truncation")
    return report, calls


def collect(orders, catalog):
    # Each distinct session runs on fresh handlers in two passes per build.
    # Batching fits the history limits. Only per-path outcomes are reused.
    warm = defaultdict(set)
    for choice in catalog:
        warm[choice.train].update(p for p in plans(choice)["combined"] if len(p) > 1)
    traces = {}
    calls = 0
    for held in CODES:
        words = sorted(set().union(*(s for train, s in warm.items() if train != held)))
        if not words:
            continue
        index = traces[held] = {}
        for start in range(0, len(words), BATCH_SIZE):
            report, count = compare(orders, held, COLD + tuple(words[start : start + BATCH_SIZE]))
            calls += count
            for path in report["paths"]:
                word = tuple(path["path"])
                check(path["after"][0] == path["after"][1], "Nonrepeating fixture")
                check(
                    all(cell_status(c) == "pass" for row in path["before"] for c in row), "Reference failed"
                )
                cells = tuple(map(cell_status, path["after"][0]))
                check(index.setdefault(word, cells) == cells, "Cold controls drifted")
                check(worst(cells) == path["gate"], "Inconsistent gate")
    return traces, calls


def empty():
    return {policy: Counter() for policy in POLICIES}


def calls_for(words):
    """Each additional bounded batch must run its own independent cold controls."""
    controls = sum(len(p) == 1 for p in words)
    extra_batches = max(0, (len(words) - controls - 1) // BATCH_SIZE)
    return 4 * (sum(map(len, words)) + controls * extra_batches)


def tally(counts, gates, schedules):
    outcomes = {name: worst(gates[p] for p in words) for name, words in schedules.items()}
    original = outcomes["original"]
    for name, gate in outcomes.items():
        counts[name][gate] += 1
        counts[name]["calls"] += calls_for(schedules[name])
        if gate != original:
            counts[name][f"{original}_to_{gate}"] += 1
    return outcomes


def totals(counts):
    fields = (
        "fail",
        "review",
        "pass",
        "calls",
        "fail_to_pass",
        "fail_to_review",
        "review_to_pass",
        "review_to_fail",
        "pass_to_fail",
        "pass_to_review",
    )
    return {name: {key: data[key] for key in fields} for name, data in counts.items()}


def tabulate(catalog, traces):
    gates = {c: {word: worst(cells) for word, cells in paths.items()} for c, paths in traces.items()}
    cold = {c: worst(scores[w] for w in COLD) for c, scores in gates.items()}
    overall, pooled = empty(), empty()
    positions, cold_counts, sensitivity = Counter(), Counter(), Counter()
    by_train = {}
    earlier_only = more_costly = different = 0
    for train, group in groupby(catalog, key=lambda row: row.train):
        choices = list(group)
        union = {policy: set() for policy in POLICIES}
        stratum = Counter()
        for choice in choices:
            schedules = plans(choice)
            for name, words in schedules.items():
                union[name].update(words)
            more_costly += sum(map(len, schedules["minimal"])) > sum(map(len, schedules["original"]))
            for held in CODES:
                if held == train:
                    continue
                results = tally(overall, gates[held], schedules)
                cold_counts[cold[held]] += 1
                different += results["minimal"] != results["shortest"]
                if len(choice.shortest) > 1 and cold[held] == "pass":
                    sensitivity["comparisons"] += 1
                    sensitivity["original_fail"] += results["original"] == "fail"
                    sensitivity["minimal_fail"] += results["minimal"] == "fail"
                for name, gate in results.items():
                    stratum[name] += gate == "fail"
                if results["original"] != "fail" or cold[held] == "fail":
                    continue
                cells = traces[held][choice.full]
                earlier_only += cells[-1] != "fail"
                if results["minimal"] != "fail":
                    first = cells.index("fail") + 1
                    position = "before" if first < choice.at else "at" if first == choice.at else "after"
                    positions[position] += 1
        for held in CODES:
            if held != train:
                tally(pooled, gates[held], union)
        by_train[train] = {
            "sessions": len(choices),
            "prefixes": len({row.full[: row.at] for row in choices}),
            "comparisons": len(choices) * (len(CODES) - 1),
            **{name + "_fail": stratum[name] for name in POLICIES},
        }
    return {
        "comparisons": sum(cold_counts.values()),
        "cold_only": dict(sorted(cold_counts.items())),
        "non_singleton_training_and_clean_held_controls": dict(sensitivity),
        "original_fail_before_last_only": earlier_only,
        "minimal_misses_by_first_failure": dict(sorted(positions.items())),
        "shortest_minimal_disagreements": different,
        "minimal_costlier_than_full_training_cases": more_costly,
        "policies": totals(overall),
        "by_training_handler": by_train,
        "pooled_comparisons": len(by_train) * (len(CODES) - 1),
        "pooled": totals(pooled),
    }


def example(orders, train, held, session):
    check(train in CODES and held in CODES and held != train, "Choose two different handler codes")
    check(2 <= len(session) <= 8 and set(session) <= set(MENU), "Expected 2–8 public order aliases")
    choice = choose(orders, train, session)
    check(choice is not None, "The selected training session has no definite failure")
    check_choice(orders, choice)
    results = {}
    for name, paths in plans(choice).items():
        report, calls = compare(orders, held, paths)
        findings = [
            {"path": row["path"], "at": i, **cell}
            for row in report["paths"]
            for i, cell in enumerate(row["after"][0], 1)
            if cell_status(cell) != "pass"
        ]
        results[name] = {"gate": report["verdict"], "calls": calls, "findings": findings}
    return {
        "training": train,
        "held": held,
        "session": list(session),
        "training_first_failure": choice.at,
        "shortest": list(choice.shortest),
        "minimal": list(map(list, choice.minima)),
        "results": results,
    }


def evaluate(orders):
    catalog = discover(orders)
    check(len(catalog) == 4990, "Training population changed")
    digest = hashlib.sha256(json.dumps(catalog, separators=(",", ":")).encode()).hexdigest()
    checked = set()
    for choice in catalog:
        key = choice.train, choice.at == len(choice.full), len(choice.minima) > 1
        if key not in checked:
            check_choice(orders, choice)
            checked.add(key)
    traces, calls = collect(orders, catalog)
    tabulation = tabulate(catalog, traces)
    verify(orders, catalog, traces, tabulation)
    return {
        "format": "rowprobekit/trigger-transfer-v1",
        "inputs_sha256": INPUTS,
        "cohort": "matched",
        "pair": 1,
        "training_sessions": 1024,
        "handlers": len(CODES),
        "training_failures": len(catalog),
        "selection_sha256": digest,
        "selection_cross_checks": len(checked),
        "distinct_held_sessions": sum(map(len, traces.values())),
        "batched_history_calls": calls,
        **tabulation,
        "example": example(orders, *EXAMPLE),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="regenerate and compare all stored bytes")
    mode.add_argument("--json", action="store_true", help="print the complete regenerated study")
    mode.add_argument("--case", nargs=2, metavar=("TRAIN", "HELD"), help="replay a custom order sequence")
    parser.add_argument("--path", nargs="+", help="order aliases for --case")
    args = parser.parse_args()
    if bool(args.path) != bool(args.case):
        parser.error("Supply --case TRAIN HELD and --path together")
    orders = Orders()
    if args.case:
        try:
            row = example(orders, *args.case, tuple(args.path))
        except ValueError as exc:
            parser.error(str(exc))
        print(encoded(row), end="")
        return
    study = evaluate(orders)
    if args.json:
        print(encoded(study), end="")
        return
    if args.check and encoded(study).encode() != SNAPSHOT.read_bytes():
        raise SystemExit("Transfer results differ from recomputation")
    print(f"{study['comparisons']:,} directed comparisons, {study['pooled_comparisons']} pooled suites")
    for name, result in study["policies"].items():
        print(
            f"{name:15} {result['fail']:,} fail, {result['review']:,} review, "
            f"{result['pass']:,} pass, {result['calls']:,} calls"
        )
    if args.check:
        print("Native checks and all stored bytes agree.")


if __name__ == "__main__":
    main()
