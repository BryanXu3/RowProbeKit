"""Counterbalance three ways of running the same read-boundary workload."""

import argparse
import json
import platform
from importlib.metadata import version
from itertools import permutations
from math import isfinite
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from integrations.oscar_orders.benchmark import code_cost
from integrations.oscar_orders.business import Sample, ensure
from integrations.oscar_orders.study import write_new

from .endpoint import MODES
from .score import judge
from .study import PROTOCOL, ROOT, contract, exercise, inventory

ARMS = ("plain", "observe", "score")
FILES = ("endpoint.py", "monitor.py", "bridge.py", "score.py")


def workload(shop, known, jobs, arm):
    replies, scores = [], []
    for mode, requests, bills in jobs:
        columns = exercise(shop, known, mode, requests, trace=arm != "plain")
        for attempts, bill in zip(columns, bills, strict=True):
            replies.extend(d.response if arm != "plain" else d for d in attempts)
            if arm == "score":
                scores.append(judge(attempts, bill))
    return replies, scores


def check_timing(data):
    ensure(data["protocol"] == PROTOCOL, "Unexpected timing protocol")
    ensure(data["code"] == {key: code_cost(ROOT / key) for key in FILES}, "Integration size changed")
    ensure((data["pairs"], data["calls_per_arm"], data["rounds"]) == (24, 1152, 12), "Workload changed")
    ensure(data["ordering"] == [list(a) for a in permutations(ARMS)] * 2, "Unexpected run order")
    for arm in ARMS:
        times = data["elapsed_ms"][arm]
        ensure(len(times) == 12 and all(0 < x and isfinite(x) for x in times), "Invalid read measurements")
        ensure(round(median(times), 4) == data["median_ms"][arm], "Unexpected measurement median")
    return data


def benchmark(sample, shop):
    known = inventory(sample)
    cases = contract(sample, "matched")
    jobs = [(mode, requests, bills) for mode in MODES for requests, bills in cases]
    expected, decisions = workload(shop, known, jobs, "score")
    ensure(len(expected) == len(jobs) * 8 == 1152 and len(decisions) == 576, "Incomplete work")
    orders = [list(order) for order in permutations(ARMS)] * 2
    times = {arm: [] for arm in ARMS}
    for n, order in enumerate([ARMS, *orders]):
        for arm in order:
            start = perf_counter_ns()
            replies, scores = workload(shop, known, jobs, arm)
            elapsed = (perf_counter_ns() - start) / 1_000_000
            ensure(
                replies == expected and scores == (decisions if arm == "score" else []), "Results changed"
            )
            if n:  # skip the preliminary warm-up
                times[arm].append(round(elapsed, 4))
    return check_timing(
        {
            "protocol": PROTOCOL,
            "code": {key: code_cost(ROOT / key) for key in FILES},
            "runtime": {
                "python": platform.python_version(),
                "os": platform.system(),
                "machine": platform.machine(),
                **{key: version(key) for key in ("Django", "django-oscar", "cachetools")},
            },
            "pairs": len(cases),
            "calls_per_arm": len(expected),
            "rounds": len(orders),
            "ordering": orders,
            "elapsed_ms": times,
            "median_ms": {key: round(median(items), 4) for key, items in times.items()},
        }
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--write", type=Path, help="Optional fresh destination for the timings")
    args = parser.parse_args()
    sample = Sample()
    data = benchmark(sample, sample.open())
    if args.write:
        write_new(args.write, data)
    print(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
