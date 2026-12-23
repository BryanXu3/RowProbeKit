"""Cost of the native request, observation and full validation on the same list pages."""

from itertools import permutations
from statistics import median
from time import perf_counter_ns

from integrations.oscar_orders.benchmark import code_cost
from integrations.oscar_orders.business import Sample, ensure
from rowprobekit import canonical

from .study import PROTOCOL, ROOT, SIZE, _measure, accounts, counters, get_pages, inspect_pages, visits

ARMS = ("native", "observe", "checked")
ORDERS = list(map(list, permutations(ARMS)))


def fixed_plan(sample):
    paged = sorted(k for k, bills in sample.bills.items() if len(bills) > SIZE)
    one = [k for k in sample.bills if k not in paged]
    short = sorted(one, key=lambda k: (len(sample.bills[k]), k))[:5]
    long = sorted((k for k in one if k not in short), key=lambda k: (-len(sample.bills[k]), k))[:5]
    plan = visits(sample, paged + short + long)
    ensure(len(paged) == 5 and len(plan) == 20, "Timing sample changed")
    return plan


def _run(store, plan, arm):
    sessions = accounts(store, plan)
    trace = arm != "native"
    start = perf_counter_ns()
    responses = get_pages(store, plan, sessions, trace=trace)
    queried = perf_counter_ns()
    results = counters(["page"]) if arm == "checked" else None
    rows = inspect_pages(plan, responses, trace=trace, outcomes=results)
    finished = perf_counter_ns()
    if results is not None:
        ensure(results["page"]["pass"] == len(plan), "Not all checks passed")
    if trace:
        counts = _measure(responses)
        ensure(
            counts["delivered"] == rows and counts["selects"] == 24 * len(plan) + rows,
            "Timing workload changed",
        )
    return (finished if results else queried) - start, rows


def summarize(samples):
    ensure(set(samples) == set(ARMS), "Unexpected methods")
    for values in samples.values():
        ensure(
            type(values) is list
            and len(values) == len(ORDERS)
            and all(type(v) is int and v > 0 for v in values),
            "Unexpected times",
        )
    result = {"median_ns": {k: round(median(v)) for k, v in samples.items()}, "vs_native_ns": {}}
    for arm in ARMS[1:]:
        diff = [b - a for a, b in zip(samples["native"], samples[arm], strict=True)]
        result["vs_native_ns"][arm] = {"min": min(diff), "median": round(median(diff)), "max": max(diff)}
    return result


def report(times, rows):
    source = {key: code_cost(ROOT / key) for key in ("native.py", "urls.py", "contents.py")}
    return {
        "protocol": PROTOCOL,
        "first_to_last": ORDERS,
        "customers": 15,
        "pages": 20,
        "requests": 40,
        "displayed": rows,
        "traced_selects": 40 * 12 + rows,
        "samples_ns": times,
        "summary": summarize(times),
        "code": source,
    }


def validate_timing(data):
    plan = fixed_plan(Sample())
    expected = report(data["samples_ns"], 2 * sum(len(job.bills) for job in plan))
    ensure(canonical(data) == canonical(expected), "Timing or adapter size differs")
    return data


def benchmark(sample, store):
    plan = fixed_plan(sample)
    timings = {arm: [] for arm in ARMS}
    rows = 2 * sum(len(job.bills) for job in plan)
    for index, methods in enumerate([ARMS, *ORDERS]):
        for arm in methods:
            ns, displayed = _run(store, plan, arm)
            ensure(displayed == rows, "HTML workload changed")
            if index:
                timings[arm].append(ns)
    return validate_timing(report(timings, rows))
