"""Interleave real local commits with reads. Publish counts, never raw histories."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from threading import Event, get_ident

from rowprobekit import HistoryTrial, canonical, ok

from ..oscar_freshness.service import ROOT as CLOCK
from ..oscar_orders.business import ensure
from .slots import EvictOnly, OrderCache

ROOT = Path(__file__).parent
CASES = ("ordinary", "overlap", "rollback", "missing")
READS = ("direct", "evict", "guard")
TIMEOUT = 30


def allocate(entries):
    # A fresh physical account and order pair for each version, condition and pass.
    return [item for item in entries for _ in range(2 * len(CASES) * len(READS))]


def plan_for(position, item, case):
    _, old, new = item
    rollback = case == "rollback"
    steps = [
        {
            "id": phase,
            "request": {"window": position, "phase": phase},
            "expect": {"pence": old if phase == "early" or rollback else new},
            "sources": ["prior" if phase == "early" or rollback else "latest"],
        }
        for phase in ("early", "later")
    ]
    return HistoryTrial(
        {
            "format": "rowprobekit/history-plan-v1",
            "name": "order-" + case,
            "steps": steps,
            "paths": [["early", "later", "later"]],
        }
    )


def _observation(index, invoice):
    # Never infer source from the amount. The physical ID must belong to this clone.
    order, pence = invoice
    aliases = {f"h{index:04d}-prev": "prior", f"h{index:04d}-last": "latest"}
    ensure(order in aliases, "Source outside this order window")
    return ok({"pence": pence}, sources=[aliases[order]])


def _once(pool, ledger, index, case, policy):
    """Read the DB on one thread. Publish/rollback on the other. Never overlap SQL."""
    cache = {"direct": None, "evict": EvictOnly(), "guard": OrderCache()}[policy]
    paused = case != "ordinary"
    cold = Event()
    resume = Event()
    counters = Counter(callbacks=0, delivered=0)
    initial = ledger.selects, ledger.inserts

    def read_before():
        row = ledger.latest(index)
        if paused:
            cold.set()
            if not resume.wait(TIMEOUT):
                raise TimeoutError("Update did not complete")
        return row

    def read(loader):
        return loader() if cache is None else cache.read(index, loader)

    def committed():
        counters["callbacks"] += 1
        if case != "missing" and cache is not None:
            cache.invalidate(index)
            counters["delivered"] += 1

    def first_reads():
        single = ledger.latest(index)
        return single, read(read_before)

    def last_reads():
        def fetch():
            return ledger.latest(index)

        return fetch(), read(fetch), read(fetch)

    early = pool.submit(first_reads)
    try:
        if paused:
            ensure(cold.wait(TIMEOUT), "Old query did not reach the fill barrier")
        else:
            early.result(timeout=TIMEOUT)
        ledger.place(index, committed, rollback=case == "rollback")
    finally:
        resume.set()
    before, first = early.result(timeout=TIMEOUT)
    after, later, again = pool.submit(last_reads).result(timeout=TIMEOUT)
    ensure(ledger.worker_id != get_ident(), "Expected an independent read thread")
    counters.update(
        reads=5,
        selects=ledger.selects - initial[0],
        inserts=ledger.inserts - initial[1],
        discarded=cache.discarded if cache is not None else 0,
    )
    ensure(counters["inserts"] == 1, "Expected one insert per transaction")
    ensure(counters["callbacks"] == int(case != "rollback"), "Unexpected callback count")
    ensure(
        counters["delivered"] == int(policy != "direct" and case not in ("missing", "rollback")),
        "Unexpected cache notice count",
    )
    return ([_observation(index, x) for x in (before, after, first, later, again)], counters)


def _record(trial, policy, attempts):
    # In a given transaction the two cold controls straddle the first warm read.
    # Grouping by path preserves observations and does not require re-running a write.
    runs = []
    for attempt, rows in enumerate(attempts, start=1):
        blocks = ([rows[0]], [rows[1]], rows[2:])
        for path, results in zip(trial.paths, blocks, strict=True):
            runs.append({"path": list(path), "attempt": attempt, "results": results})
    return {
        "format": "rowprobekit/history-log-v1",
        "build": policy,
        "plan_sha256": trial.digest,
        "runs": runs,
    }


def _measure(trial, reference, candidate):
    reports = trial.assess_both(reference, candidate)
    for report in reports.values():
        summary = report["summary"]
        ensure(summary["before"]["all"]["pass"] == 3, "Direct lookup did not match the ledger")
        ensure(summary["after"]["cold"]["pass"] == 2, "Cold read differs from the ledger")
        ensure(summary["after"]["calls"] == 10, "Unexpected number of queries")
        ensure(report["verdict"] in ("pass", "fail"), "Incomplete transaction observation")
    warm = reports["full"]["paths"][-1]["after"]
    ensure(warm[0] == warm[1], "Repeat changed a decision")
    ensure(warm[0][0] == {"reply": "match", "origin": "match"}, "First query missed its snapshot")
    ensure(warm[0][1] == warm[0][2], "Later calls disagree")
    stale = reports["full"]["verdict"] == "fail"
    changed = reports["reply"]["verdict"] == "fail"
    ensure(not changed or stale, "Amount changed without source evidence")
    return {"stale": int(stale), "changed": int(changed), "hidden": int(stale and not changed)}


def expected_cost(case, policy, n):
    # An independent accounting check, separate from the measured ORM counts.
    received = policy != "direct" and case in ("ordinary", "overlap")
    discarded = policy == "guard" and case == "overlap"
    reloads = policy != "direct" and (case == "ordinary" or discarded)
    return {
        "reads": 10 * n,
        "selects": 2 * n * (5 if policy == "direct" else 3 + int(reloads)),
        "inserts": 2 * n,
        "callbacks": 2 * n * int(case != "rollback"),
        "delivered": 2 * n * int(received),
        "discarded": 2 * n * int(discarded),
    }


def check_rows(result, entries):
    n = len(entries)
    equal = sum(a == b for _, a, b in entries)
    ensure(result["windows"] == n and result["equal"] == equal, "Wrong transaction cohort")
    ensure(set(result["cases"]) == set(CASES), "Missing transaction order")
    for case, variants in result["cases"].items():
        ensure(set(variants) == set(READS), "Wrong cache comparison")
        for policy, row in variants.items():
            stale = (policy == "evict" and case == "overlap") or (policy != "direct" and case == "missing")
            expected = (
                {"stale": n, "hidden": equal, "changed": n - equal}
                if stale
                else dict.fromkeys(("stale", "hidden", "changed"), 0)
            )
            ensure(row == {**expected, **expected_cost(case, policy, n)}, "Review transaction accounting")
    transactions = 2 * n * len(READS) * len(CASES)
    ensure(result["initial"] == transactions, "Unexpected database seed")
    ensure(result["final"] == 2 * transactions - 2 * n * len(READS), "Unexpected rollback balance")
    ensure(
        result["protocol"] == sha256((ROOT / "PROTOCOL.md").read_bytes()).hexdigest(), "Protocol changed"
    )
    ensure(result["source"] == sha256((CLOCK / "windows.json").read_bytes()).hexdigest(), "Windows changed")


def evaluate(entries, ledger, *, verbose=False):
    totals = {c: {k: Counter() for k in READS} for c in CASES}
    digest = sha256()
    initial = ledger.count()
    index = 0
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="order-reader") as pool:
        for position, item in enumerate(entries, 1):
            for case in CASES:
                trial = plan_for(position, item, case)
                ref = None
                for policy in READS:
                    attempts = []
                    acc = totals[case][policy]
                    for _ in range(2):
                        index += 1
                        rows, cost = _once(pool, ledger, index, case, policy)
                        attempts.append(rows)
                        acc.update(cost)
                    capture = _record(trial, policy, attempts)
                    digest.update(canonical(capture))
                    if policy == "direct":
                        ref = {**capture, "build": "reference"}
                    acc.update(_measure(trial, ref, capture))
            if verbose and position % 500 == 0:
                print("Verified", position, "windows", flush=True)
    result = {
        "windows": len(entries),
        "equal": sum(a == b for _, a, b in entries),
        "initial": initial,
        "final": ledger.count(),
        "cases": {case: {k: dict(v) for k, v in rows.items()} for case, rows in totals.items()},
        "protocol": sha256((ROOT / "PROTOCOL.md").read_bytes()).hexdigest(),
        "source": sha256((CLOCK / "windows.json").read_bytes()).hexdigest(),
        "observations": digest.hexdigest(),
    }
    check_rows(result, entries)
    return result
