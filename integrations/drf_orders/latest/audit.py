"""Reconstruct cache counts from latest-order frequencies without importing the native service."""

import argparse
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from integrations.drf_orders.audit import DIGEST, INVOICES, read, same

OUTPUT = Path(__file__).with_name("results.json")


def expected(n, *, overlap=False, cross=False, unequal=False, refuse=False, prepared=True, block=False):
    """A miss loads one model. A request refused before cache access never reaches SQLite."""
    hit = prepared and overlap and not block
    stale = hit and refuse
    wrong = hit and cross
    mismatch = stale or (wrong and unequal)
    return {
        "requests": n,
        "warmups": n if prepared else 0,
        "status_200": n if not refuse or stale else 0,
        "status_403": n if refuse and not stale else 0,
        "hits": n if hit else 0,
        "skipped": n if block else 0,
        "misses": 0 if block or hit else n,
        "selects": 0 if block or hit else n,
        "wrong_origin": n if wrong else 0,
        "reply_fail": n if mismatch else 0,
        "combined_fail": n if wrong or stale else 0,
        "combined_review": 0,
        "hidden_fail": n if mismatch else 0,
        "hidden_review": n if hit and not mismatch else 0,
    }


def reconstruct():
    same(sha256(INVOICES.read_bytes()).hexdigest(), DIGEST)
    orders = read(INVOICES)["orders"]
    newest = {}
    for row in orders:
        buyer = row["buyer"]
        if buyer not in newest or row["minute"] > newest[buyer]["minute"]:
            newest[buyer] = row
    n = len(newest)
    prices = {k: v["pence"] for k, v in newest.items()}
    histogram = Counter(prices.values())
    switches = sum(x * (x - 1) for x in histogram.values())
    matched = sum(x for x in histogram.values() if x > 1)
    # Independent check of the first admissible rotation with the same buyer marginals.
    left, right = [], []
    for a in sorted(prices):
        for b in sorted(prices):
            if a != b and prices[a] == prices[b]:
                left.append(a)
                right.append(b)
    same(len(left), switches)
    for shift in range(1, switches):
        distinct = {(a, right[(i + shift) % switches]) for i, a in enumerate(left)}
        if len(distinct) == switches and all(prices[a] != prices[b] for a, b in distinct):
            break
    else:
        raise ValueError("Unmatched buyer rotation")
    same([len(orders), n, switches, matched, shift], [926, 176, 52, 49, 13])
    policies = {}
    for key in ("shared", "scoped", "guarded", "fixed"):
        scoped = key in ("scoped", "fixed")
        early = key in ("guarded", "fixed")
        policies[key] = {
            "equal": expected(switches, overlap=not scoped, cross=True),
            "different": expected(switches, overlap=not scoped, cross=True, unequal=True),
            "repeat": expected(n, overlap=True),
            "revoked": expected(n, overlap=True, refuse=True, block=early),
            "cold": expected(n, prepared=False, refuse=True, block=early),
        }
    return {
        "format": "latest-cache-v1",
        "orders": len(orders),
        "buyers": n,
        "matched_buyers": matched,
        "rotation": shift,
        "policies": policies,
    }


def checked(path=OUTPUT):
    actual = read(path)
    same(actual, reconstruct())
    return actual


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", required=True, action="store_true")
    parser.parse_args()
    checked()
    print("Verified 20 cache controls, including 52 equal and 52 matched unequal buyer switches.")
