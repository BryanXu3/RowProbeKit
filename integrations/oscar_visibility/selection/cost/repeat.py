"""Summarize complete blocks from independent process launches, or verify the saved arithmetic."""

import argparse
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from integrations.oscar_visibility.selection.cost import run

HERE = Path(__file__).resolve().parent
OUTPUT = HERE / "timings.json"
SEEDS = (7, 17, 27, 37, 47)
FIELDS = ("python", "sqlite", "django", "django_oscar", "selects")
METHODS = run.METHODS
COMPARISONS = (("single", "bare"), ("single", "declared"), ("paired", "single"))


def require(ok):
    if not ok:
        raise ValueError("Invalid timing evidence")


def compact(observation, seed):
    require(observation["format"] == "rowprobekit/oscar-card-cost-v1")
    require(observation["rounds"] == 1 and observation["seed"] == seed)
    rows = {mode: [] for mode in run.MODES}
    expected = list(run.schedule(1, seed))
    for (mode, order, first), record in zip(expected, observation["samples_ns"], strict=True):
        require((record["mode"], tuple(record["order"]), record["profile_first"]) == (mode, order, first))
        # Always store durations in METHODS order, irrespective of execution order.
        rows[mode].append([record["plain"][m]["gate"] for m in METHODS])
    return rows


def capture():
    runs = []
    settings = None
    for seed in SEEDS:
        child = subprocess.run(
            [sys.executable, "-IB", str(HERE / "run.py"), "--json", "--rounds", "1", "--seed", str(seed)],
            capture_output=True,
            check=True,
            timeout=180,
        )
        result = json.loads(child.stdout)
        current = {key: result[key] for key in FIELDS}
        if settings is None:
            settings = current
        require(settings == current)
        runs.append(compact(result, seed))
    return {
        "format": "rowprobekit/oscar-card-launches-v1",
        "settings": settings,
        "methods": list(METHODS),
        "seeds": list(SEEDS),
        "nanoseconds": runs,
        "summary": summarize(runs),
    }


def summarize(runs):
    """Use medians within each process. Keep the individual estimates to show variation."""
    require(len(runs) == len(SEEDS))
    result = {}
    for mode in run.MODES:
        medians, gaps = {name: [] for name in METHODS}, {}
        for seed, batch in zip(SEEDS, runs, strict=True):
            require(set(batch) == set(run.MODES))
            rows = batch[mode]
            require(len(rows) == 24)
            orders = [order for name, order, _ in run.schedule(1, seed) if name == mode]
            require(len(set(orders)) == 24)
            for row in rows:
                require(len(row) == len(METHODS) and all(type(v) is int and v > 0 for v in row))
            for index, method in enumerate(METHODS):
                require(Counter(order[index] for order in orders) == dict.fromkeys(METHODS, 6))
                medians[method].append(median(row[index] for row in rows))
            for left, right in COMPARISONS:
                i, j = METHODS.index(left), METHODS.index(right)
                gaps.setdefault(left + "_minus_" + right, []).append(
                    median(row[i] - row[j] for row in rows)
                )

        def us(groups):
            return {key: [run.to_us(v) for v in group] for key, group in groups.items()}

        def aggregate(groups):
            return {key: run.to_us(median(group)) for key, group in groups.items()}

        result[mode] = {
            "per_launch_us": us(medians),
            "per_launch_paired_delta_us": us(gaps),
            "median_us": aggregate(medians),
            "paired_delta_us": aggregate(gaps),
        }
    return result


def verify(report):
    require(report["format"] == "rowprobekit/oscar-card-launches-v1")
    require(report["methods"] == list(METHODS) and report["seeds"] == list(SEEDS))
    settings = report["settings"]
    require(set(settings) == set(FIELDS))
    require((settings["django"], settings["django_oscar"]) == ("5.2.20", "4.2.1"))
    base = {"first": 2, "writer": 1, "lookup": 2, "probe": 0}
    check = {**base, "probe": 1}
    expected = {
        "bare": base,
        "declared": check,
        "single": check,
        "paired": {k: 2 * v for k, v in check.items()},
    }
    require(expected == settings["selects"])
    require(report["summary"] == summarize(report["nanoseconds"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--check", action="store_true", help="check saved block counts, budgets and arithmetic"
    )
    mode.add_argument("--measure", action="store_true", help="run five fresh Python processes")
    args = parser.parse_args()
    report = capture() if args.measure else json.loads(OUTPUT.read_bytes())
    verify(report)
    print(json.dumps(report if args.measure else report["summary"], separators=(",", ":")))


if __name__ == "__main__":
    main()
