"""Time paired native batches in one process. Emit counts and elapsed times, never response data."""

import gc
import json
import sys
from contextlib import nullcontext
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from integrations.drf_orders.protocol import HERE, configure, require, schedule  # noqa: E402


def batch(jobs, watched):
    from rest_framework.test import APIClient

    from integrations.drf_orders.observer import classify, observe
    from integrations.drf_orders.replay import unique, unpack
    from integrations.drf_orders.service import Order, Orders

    gc.collect()
    start = perf_counter_ns()
    for job in jobs:
        client = APIClient()
        client.force_authenticate(user=SimpleNamespace(buyer=job.buyer, is_authenticated=True))
        with observe(Orders, Order) if watched else nullcontext() as trace:
            response = client.get(job.url, HTTP_ACCEPT="application/json")
        require(response.status_code == 200, "Expected native success")
        final = unpack(json.loads(response.content, object_pairs_hook=unique), job)
        require(final == tuple(row.pence for row in job.rows), "Native amounts differ")
        if watched:
            fields = unpack(response.data, job)
            for row, field, amount in zip(job.rows, fields, final, strict=True):
                result = classify(
                    trace, job.buyer, row.order, row.pence, field, amount, response.accepted_renderer
                )
                require(result[2] == "pass", "Native trace failed")
    return perf_counter_ns() - start


def rewrite_batch(jobs, tagged):
    from integrations.drf_orders.replay import request

    arm = "tagged_swap" if tagged else "after_render"
    gc.collect()
    start = perf_counter_ns()
    for job in jobs:
        _, _, evidence = request(job, arm, True)
        failures = sum(row[2] == "fail" for row in evidence[0])
        require(failures == (2 if tagged else 0), "Unexpected callback observation")
    return perf_counter_ns() - start


def paired(jobs, run=batch):
    for watched in (False, True):
        run(jobs, watched)
    samples = []
    for i in range(6):
        first = bool(i % 2)
        times = {side: run(jobs, side) for side in (first, not first)}
        samples.append([times[False], times[True]])
    return {
        "requests_per_batch": len(jobs),
        "samples_ns": samples,
        "median_plain_ns": round(median(a for a, _ in samples)),
        "median_observed_ns": round(median(b for _, b in samples)),
        "median_paired_delta_ns": round(median(b - a for a, b in samples)),
    }


def measure():
    invoices, jobs = schedule()
    configure(invoices)

    def code(filename):
        lines = (HERE / filename).read_text(encoding="utf-8").splitlines()
        return sum(bool(s.strip()) and not s.lstrip().startswith("#") for s in lines)

    return {
        "format": "order-api-cost-v1",
        "observer_nonblank_noncomment": code("observer.py"),
        "terminal_nonblank_noncomment": code("terminal.py"),
        "python": ".".join(map(str, sys.version_info[:3])),
        "order": ["plain", "observed"] * 3,
        "endpoints": {key: paired(arms["native"]) for key, arms in jobs.items()},
        "rewrite": paired(jobs["list"]["after_render"] * 20, rewrite_batch),
    }


def main():
    try:
        print(json.dumps(measure(), indent=2))
    except Exception:  # noqa: BLE001 - private inputs must not reach diagnostic output
        print("Cannot time the local order API. Check dependencies and the frozen input.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
