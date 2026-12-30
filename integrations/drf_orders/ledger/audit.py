"""Derive control counts from the frozen sample without Django, native code or RowProbeKit."""

import argparse
import sys
from collections import defaultdict
from hashlib import sha256
from itertools import pairwise, permutations
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from integrations.drf_orders.audit import DIGEST, INVOICES, read, same

OUTPUT = Path(__file__).with_name("results.json")
TIMING = OUTPUT.with_name("timing.json")


def population():
    same(sha256(INVOICES.read_bytes()).hexdigest(), DIGEST)
    rows = read(INVOICES)["orders"]
    by_buyer = defaultdict(dict)
    for row in rows:
        by_buyer[row["buyer"]][row["minute"]] = row["pence"]
    histories = []
    for buyer in sorted(by_buyer):
        amounts = by_buyer[buyer]
        if len(amounts) < 2:
            raise ValueError("Short history")
        histories.append([amounts[t] for t in sorted(amounts)])
    same(sum(map(len, histories)), len(rows))
    adjacent = [pair for prices in histories for pair in pairwise(prices)]
    equal = [(a, b) for a, b in adjacent if a == b]
    latest = [(prices[-2], prices[-1]) for prices in histories]
    earliest = [(prices[0], prices[0]) for prices in histories]
    same(
        [len(rows), len(latest), len(adjacent), len(equal), sum(a == b for a, b in latest)],
        [926, 176, 750, 4, 2],
    )
    return adjacent, equal, latest, earliest


def control(key, event, advanced, prices):
    # Key equivalence is computed algebraically. Reconstruct the expected
    # observables without accessing any view, cache, SQL or serializer.
    same_head = event in ("repeat", "backfill", "correct", "restore")
    scope = event == "narrow"
    hit = {
        "cutoff": not scope,
        "grant": not (scope and advanced),
        "ledger": scope or not advanced,
        "both": not advanced,
        "row": same_head,
        "version": event in ("repeat", "backfill"),
        "direct": False,
    }[key]
    n = len(prices)
    hits = n if hit else 0
    absent = n - hits if event == "empty" else 0
    metadata = n if key in ("ledger", "both", "row", "version") else 0
    skip_read = absent if key in ("row", "version") else 0
    incorrect = hits if event not in ("backfill", "repeat") else 0
    wrong_record = 0 if event == "restore" else incorrect
    same_amount = sum(a == b for a, b in prices) if hit and event in ("append", "cancel", "narrow") else 0
    reply = wrong_record - same_amount
    a, b = prices[0]
    older = {"row": "A", "version": 1, "pence": a}
    newer = {"row": "B", "version": 1, "pence": b}
    warm = older if event == "append" else newer
    expected = {
        "correct": {"row": "B", "version": 2, "pence": b + 1},
        "restore": {"row": "B", "version": 3, "pence": b},
        "cancel": older,
        "narrow": older,
        "empty": None,
    }.get(event, newer)
    return {
        "requests": n,
        "hits": hits,
        "meta_selects": metadata,
        "amount_selects": n - hits - skip_read,
        "absent": absent,
        "reply_fail": reply,
        "record_fail": wrong_record,
        "outside": hits if event in ("cancel", "empty", "narrow") else 0,
        "stale": hits if event == "append" else 0,
        "version_diff": hits if event in ("correct", "restore") else 0,
        "full_fail": incorrect,
        "full_review": 0,
        "id_fail": wrong_record,
        "id_review": hits - wrong_record,
        "hidden_fail": reply,
        "hidden_review": hits - reply,
        "example": {"warm": warm, "expected": expected, "observed": warm if hit else expected},
    }


def reconstruct():
    adjacent, equal, latest, earliest = population()
    policies = {}
    for key in ("cutoff", "grant", "ledger", "both", "row", "version", "direct"):
        policies[key] = {}
        for event in ("append", "backfill", "correct", "restore", "cancel", "empty", "narrow", "repeat"):
            prices = {"append": adjacent, "empty": earliest}.get(event, latest)
            policies[key][event] = {}
            for signal in ("advanced", "held"):
                advanced = signal == "advanced"
                cell = control(key, event, advanced, prices)
                if event == "append":
                    cell["equal_prices"] = control(key, event, advanced, equal)
                policies[key][event][signal] = cell
    return {
        "format": "ledger-edits-v1",
        "buyers": len(latest),
        "orders": len(adjacent) + len(latest),
        "adjacent": len(adjacent),
        "equal": len(equal),
        "policies": policies,
    }


def checked(path=OUTPUT):
    actual = read(path)
    same(actual, reconstruct())
    return actual


def checked_timing(path=TIMING):
    """Validate the arithmetic of the saved samples. Wall time is not deterministic."""
    data = read(path)
    keys = ("both", "version", "direct")
    expected = {}
    try:
        for event in ("repeat", "backfill", "correct"):
            samples = data["cases"][event]["batch_ns"]
            if type(samples) is not dict or set(samples) != set(keys):
                raise ValueError("Unexpected timing policies")
            for values in samples.values():
                if (
                    type(values) is not list
                    or len(values) != 6
                    or not all(type(value) is int and 0 < value < 10**12 for value in values)
                ):
                    raise ValueError("Unexpected timing batch")
            expected[event] = {
                "signal": "held" if event == "repeat" else "advanced",
                "probes_per_batch": 176,
                "batch_ns": samples,
                "median_per_get_ns": {key: round(median(samples[key]) / 176) for key in keys},
            }
    except (KeyError, TypeError) as exc:
        raise ValueError("Malformed timing samples") from exc
    same(
        data,
        {
            "format": "ledger-timing-v1",
            "python": "3.12.14",
            "order": list(permutations(keys)),
            "cases": expected,
        },
    )
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--check", action="store_true", required=True)
    parser.parse_args()
    checked()
    checked_timing()
    print("Verified 112 controls, 14 equal-price subsets, examples and paired timing arithmetic.")
