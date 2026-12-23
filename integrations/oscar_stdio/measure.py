"""Timing summaries are reproducible from integer nanoseconds, independent of SDK availability."""

import platform
from statistics import median

from integrations.oscar_orders.business import ensure

from .playback import LENGTHS, PROTOCOL
from .reconcile import summary

STAGES = ("startup", "direct", "stdio", "close", "check")
SAMPLES = ("direct_calls", "stdio_calls")
ORDER = ["direct", "stdio"] * 3


def rank(times, percentile):
    """Nearest rank, rounding up. This is not interpolated."""
    ensure(0 < percentile <= 100 and times, "Expected positive percentile and nonempty sample")
    return sorted(times)[(len(times) * percentile + 99) // 100 - 1]


def summarize(records):
    ensure(len(records) == len(ORDER), "Need six timing rounds")
    for row in records:
        ensure(set(row) == set(STAGES + SAMPLES), "Unknown timing field")
        ensure(all(type(row[k]) is int and row[k] > 0 for k in STAGES), "Expected positive times")
        for sample in SAMPLES:
            values = row[sample]
            ensure(
                len(values) == LENGTHS["matched"] and all(type(n) is int and n > 0 for n in values),
                "Wrong number or type of timings",
            )
            ensure(sum(values) <= row[sample[:-6]], "Calls exceed batch time")
    result = {"medians_ns": {key: round(median(r[key] for r in records)) for key in STAGES}}
    for name in SAMPLES:
        values = [n for row in records for n in row[name]]
        result[name] = {"n": len(values), "p50_ns": rank(values, 50), "p95_ns": rank(values, 95)}
    return result


def validate(data):
    ensure(data["protocol"] == PROTOCOL and data["first"] == ORDER, "Check transport order")
    ensure(data["summary"] == summarize(data["rounds_ns"]), "Changed timing summary")
    evidence = data["verified_per_round"]
    ensure(
        evidence == summary("matched", evidence["groups"], evidence["mcp_protocol"]),
        "Timing workload changed",
    )
    return data


def benchmark(replay):
    from .run import compare

    baseline, _ = compare(replay, "matched")
    rounds = []
    for first in ORDER:
        actual, ticks = compare(replay, "matched", child_first=first == "stdio")
        ensure(actual == baseline, "Workload changed")
        rounds.append(ticks)
    return validate(
        {
            "protocol": PROTOCOL,
            "runtime": {
                "python": platform.python_version(),
                "arch": platform.machine(),
                "os": platform.system(),
            },
            "first": ORDER,
            "verified_per_round": baseline,
            "rounds_ns": rounds,
            "summary": summarize(rounds),
        }
    )
