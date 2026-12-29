"""Reconstruct count expectations independently of Django and check_latest."""

import argparse
import sys
from collections import defaultdict
from hashlib import sha256
from itertools import pairwise
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from integrations.drf_orders.audit import DIGEST, INVOICES, read, same

OUTPUT = Path(__file__).with_name("results.json")


def expected(n, ties, change, hit):
    displaced = hit and change != "repeat"
    incorrect = n if displaced else 0
    detectable = incorrect - ties if displaced else 0
    return {
        "requests": n,
        "hits": n if hit else 0,
        "selects": 0 if hit else n,
        "outside": incorrect if change == "narrow" else 0,
        "stale": incorrect if change == "expand" else 0,
        "reply_fail": detectable,
        "combined_fail": incorrect,
        "combined_review": 0,
        "hidden_fail": detectable,
        "hidden_review": n - detectable if hit else 0,
    }


def reconstruct():
    same(sha256(INVOICES.read_bytes()).hexdigest(), DIGEST)
    rows = read(INVOICES)["orders"]
    times = defaultdict(dict)
    for row in rows:
        times[row["buyer"]][row["minute"]] = row["pence"]
    buyers = len(times)
    orders = sum(map(len, times.values()))
    same(len(rows), orders)
    adjacent = orders - buyers
    equal = sum(a == b for log in times.values() for a, b in pairwise(map(log.get, sorted(log))))
    same([orders, buyers, adjacent, equal], [926, 176, 750, 4])
    policies = {}
    for key in ("buyer", "revision", "cutoff"):
        policies[key] = {}
        for change in ("narrow", "expand", "repeat"):
            n = buyers if change == "repeat" else adjacent
            hits = {"buyer": {"held", "bumped"}, "revision": {"held"}, "cutoff": set()}
            if change == "repeat":
                hits["cutoff"] = {"held", "bumped"}
            policies[key][change] = {}
            for revision in ("held", "bumped"):
                hit = revision in hits[key]
                cell = expected(n, equal, change, hit)
                if change != "repeat":
                    cell["equal_prices"] = expected(equal, equal, change, hit)
                policies[key][change][revision] = cell
    return {
        "format": "grant-windows-v1",
        "orders": orders,
        "buyers": buyers,
        "adjacent": adjacent,
        "equal": equal,
        "policies": policies,
    }


def checked(path=OUTPUT):
    data = read(path)
    same(data, reconstruct())
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", required=True, action="store_true")
    parser.parse_args()
    checked()
    print(
        "Verified 18 controls across 750 adjacent pairs, including 4 equal prices, and 176 repeat buyers."
    )
