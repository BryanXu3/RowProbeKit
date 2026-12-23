"""Time matched batches of untraced history GETs with line quantities or per-order sums."""

from hashlib import sha256
from statistics import median
from time import perf_counter_ns

from integrations.oscar_orders.business import Sample, ensure
from rowprobekit import canonical

from .fields import _get, _totals, verify_items
from .measure import fixed_plan
from .study import ROOT, accounts
from .units import units

PROTOCOL_FILE = ROOT / "ROLLUP.md"
METHODS = ("lean", "sum")
ORDER = (METHODS, METHODS[::-1]) * 3


def _workload(plan, amounts):
    # Preserve the projection study's one-pass counts. Each batch visits those pages twice.
    return {
        **_totals(plan, amounts),
        "protocol": sha256(PROTOCOL_FILE.read_bytes()).hexdigest(),
        "requests": 2 * len(plan),
    }


def _summary(samples):
    ensure(type(samples) is dict and samples.keys() == set(METHODS), "Unexpected timing methods")
    for values in samples.values():
        ensure(
            type(values) is list
            and len(values) == len(ORDER)
            and all(type(t) is int and t > 0 for t in values),
            "Expected six positive integer batch durations",
        )
    paired = [b - a for a, b in zip(samples["lean"], samples["sum"], strict=True)]
    return {
        "order": [list(pair) for pair in ORDER],
        "samples_ns": samples,
        "median_ns": {method: round(median(values)) for method, values in samples.items()},
        "paired_ns": paired,
        "delta_ns": round(median(paired)),
    }


def validate_timing(data) -> None:
    """Rebuild the workload and paired statistics offline from the two raw series."""
    ensure(type(data) is dict, "Expected a timing record")
    raw = canonical(data)
    expected = {**_workload(fixed_plan(Sample()), units()), **_summary(data.get("samples_ns"))}
    ensure(raw == canonical(expected), "Rollup timing record differs")


def _batch(store, plan, amounts, method):
    clients = accounts(store, plan)
    start = perf_counter_ns()
    visits = _get(store, plan, clients, method, False)
    elapsed = perf_counter_ns() - start
    ensure(len(visits) == 2, "Expected two history passes")
    for pages in visits:
        for job, page in zip(plan, pages, strict=True):
            verify_items(job, page, amounts)
    return elapsed


def measure(store, sample, amounts) -> dict:
    plan = fixed_plan(sample)
    result = _workload(plan, amounts)
    samples = {method: [] for method in METHODS}
    for method in METHODS:
        _batch(store, plan, amounts, method)
    for pair in ORDER:
        for method in pair:
            samples[method].append(_batch(store, plan, amounts, method))
    result.update(_summary(samples))
    validate_timing(result)
    return result
