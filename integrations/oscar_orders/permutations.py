"""Replay the declaration-order comparison in PLANS.md against one fixed ledger pair."""

import argparse
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path

from rowprobekit import HistoryTrial, canonical, schedule

from .adapter import adapt, make_trial
from .business import CODES, ROOT, Sample, asset, ensure, factory
from .plans import BUDGETS
from .study import handcheck, score, write_new

SCHEDULER = "97f18669bdeadc464b3c3e7801b1fdf15e730e68e896e5adb9cb9bb14d4a9b14"
ORDERS = range(64)


def scheduled(pair, budget, index=None):
    plan = make_trial(pair).plan
    plan["paths"] = []  # Never feed the hand-picked histories to the scheduler.
    if index is not None:
        prefix = f"shop-permutation-v1/{index}/"
        plan["steps"].sort(key=lambda step: sha256((prefix + step["id"]).encode()).digest())
    trial = HistoryTrial(schedule.schedule_history(plan, budget=budget))
    ensure(trial.calls_per_pass == budget, "Plan did not fill the declared budget")
    return trial


def matched(trial, index):
    """Sample without replacement within each length, including words like A A A."""
    plan = trial.plan
    names = [step["id"] for step in plan["steps"]]
    prefix = f"shop-random-v1/{trial.calls_per_pass}/{index}/"

    def rank(word):
        return sha256((prefix + "/".join(word)).encode()).digest()

    # Every word gets a pseudorandom priority. The same ordered sample is used for
    # all versions. Sorting avoids dependence on a particular Python RNG release.
    pools = {}
    for size in sorted(set(map(len, plan["paths"]))):
        pools[size] = iter(sorted(product(names, repeat=size), key=rank))
    plan["paths"] = [list(next(pools[len(path)])) for path in plan["paths"]]
    control = HistoryTrial(plan)
    ensure(control.paths[: len(names)] == trial.paths[: len(names)], "Cold controls differ")
    ensure(list(map(len, control.paths)) == list(map(len, trial.paths)), "Path lengths differ")
    return control


def evaluate(trial, pair, truth):
    """Use both real passes, independent sessions per path and an independent ledger oracle."""
    ledger = {
        (bill["buyer"], rank): (bill["order"], bill["pence"])
        for bills in pair
        for rank, bill in enumerate(bills, 1)
    }

    def lookup(buyer, rank):
        return ledger[buyer, rank]

    before = trial.capture("reference", adapt(factory("reference", lookup)))
    reference, events = handcheck(pair, before)
    calls = 2 * trial.calls_per_pass
    ensure(sum(events.values()) == calls and reference["full"] == "pass", "Bad ledger reference")
    versions = {}
    for code in CODES:
        log = trial.capture(code, adapt(factory(code, lookup)))
        verdicts, events = handcheck(pair, log)
        result = trial.assess(before, log)
        ensure(result["verdict"] == verdicts["full"], "Assessment differs from ledger oracle")
        ensure(result["summary"]["after"]["calls"] == sum(events.values()) == calls, "Short run")
        versions[code] = verdicts

    # Share the study's classification rule; no labels enter either plan generator.
    record = {"versions": versions}
    score({"regular": {"offline": record}}, truth)
    return record["summary"]["full"], {code: row["full"] for code, row in versions.items()}


def check_original(trial, summary, verdicts, archived, pairs):
    """The Oscar archive reports group totals. Check unanimity before using them for pair one."""
    ensure(archived["pairs"] == pairs, "Different regular cohort")
    ensure(archived["paths"] == list(map(list, trial.paths)), "Different Oscar schedule")
    ensure(archived["summary"]["full"] == summary, "Different Oscar summary")
    for code, verdict in verdicts.items():
        counts = archived["versions"][code]["counts"]
        ensure(counts.get("full_" + verdict) == pairs, f"Oscar verdict differs for {code}")
        ensure(counts["calls"] == 2 * trial.calls_per_pass * pairs, "Different Oscar call count")


def distribution(rows, truth):
    def histogram(field):
        return dict(Counter(str(len(row[field])) for row in rows))

    found = [len(row["found"]) for row in rows]
    return {
        "found_min": min(found),
        "found_max": max(found),
        "found_total": sum(found),
        "histograms": {field: histogram(field) for field in rows[0]},
        "found_by_version": {
            code: sum(code in row["found"] for row in rows)
            for code in CODES
            if truth[code]["kind"] == "fail"
        },
    }


def compare(pair, budget, truth, archive, pairs):
    original = scheduled(pair, budget)
    summary, verdicts = evaluate(original, pair, truth)
    check_original(original, summary, verdicts, archive, pairs)
    selected, random = [], []
    wins = {"scheduler": 0, "tie": 0, "random": 0}
    receipt = sha256()
    orders = set()
    for index in ORDERS:
        trial = scheduled(pair, budget, index)
        orders.add(trial.paths[:8])
        control = matched(trial, index)
        for plan, group in ((trial, selected), (control, random)):
            row, verdicts = evaluate(plan, pair, truth)
            receipt.update(canonical([index, plan.digest, verdicts]))
            group.append(row)
        a, b = len(selected[-1]["found"]), len(random[-1]["found"])
        wins["scheduler" if a > b else "random" if b > a else "tie"] += 1
    ensure(len(orders) == len(ORDERS), "Duplicate declaration order")
    return {
        "calls_per_version_per_pass": budget,
        "calls_per_plan": {"reference": 2 * budget, "candidates": len(CODES) * 2 * budget},
        "original": summary,
        "scheduler": distribution(selected, truth),
        "random": distribution(random, truth),
        "paired_more_found": wins,
        "paired_plans_and_verdicts_sha256": receipt.hexdigest(),
    }, [set(row["found"]) for row in selected]


def change(previous, current):
    # Each index represents the same declaration order across all budgets.
    lost = Counter()
    fewer = 0
    for earlier, later in zip(previous, current, strict=True):
        lost.update(earlier - later)
        fewer += len(earlier) > len(later)
    return {"lost_by_version": dict(lost), "orders_with_fewer_found": fewer}


def replay():
    ensure(sha256(Path(schedule.__file__).read_bytes()).hexdigest() == SCHEDULER, "Scheduler changed")
    sample = Sample()
    pair = sample.pair("regular", 1)
    truth = asset("truth.json")
    plans = asset("plans.json")
    inputs = sha256((ROOT / "frozen.json").read_bytes()).hexdigest()
    ensure(plans["inputs"] == inputs, "Oscar used different frozen inputs")
    budgets = {}
    previous = None
    for budget in BUDGETS:
        archive = plans["groups"]["regular"][str(budget)]
        row, found = compare(pair, budget, truth, archive, len(sample.cohorts["regular"]))
        if previous is not None:
            row["scheduler_change_from_previous_budget"] = change(previous, found)
        budgets[str(budget)] = row
        previous = found
    return {
        "inputs": inputs,
        "scheduler_sha256": SCHEDULER,
        "scope": "Full evidence mode on regular pair 1. Same buyers and fixtures, no new samples.",
        "backend": "In-memory ledger. Only original schedules checked against archived Oscar group counts.",
        "versions": dict(Counter(item["kind"] for item in truth.values())),
        "passes": 2,
        "cold_steps_per_pass": 8,
        "orders_per_arm": len(ORDERS),
        "order_key": "Ascending SHA256(shop-permutation-v1/{index}/{step}), decimal index 0..63.",
        "random_key": (
            "Ascending SHA256(shop-random-v1/{budget}/{index}/{step1}/{step2}/...) over each length's "
            "Cartesian product. Draw without replacement in scheduled length order. Repeated steps allowed."
        ),
        "histograms": "Keys count versions, values count plans. The original order is separate.",
        "budgets": budgets,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    output = parser.add_mutually_exclusive_group(required=True)
    output.add_argument("--check", action="store_true")
    output.add_argument("--write", type=Path)
    args = parser.parse_args()
    result = replay()
    for budget, row in result["budgets"].items():
        print(budget, "original", row["original"]["found"], "paired", row["paired_more_found"])
    if args.check:
        ensure(canonical(result) == canonical(asset("permutations.json")), "Order comparison changed")
        print("OK · Matched schedules, ledger verdicts and original Oscar summaries agree")
    else:
        write_new(args.write, result)


if __name__ == "__main__":
    main()
