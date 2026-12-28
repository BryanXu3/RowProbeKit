"""Aggregate-only evidence on the existing frozen Oscar page study. Use a fresh process."""

import argparse
import json
import sys
from collections import Counter
from importlib.metadata import version
from itertools import combinations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from integrations.oscar_page.amounts import run

ARMS = ("native", "equal_swap", "different_swap")
OUTPUT = Path(__file__).with_name("aggregate.json")


def schedule(plan):
    """Choose both controls from the pre-import ledger, without inspecting any response."""
    jobs = {arm: [] for arm in ARMS}
    totals = Counter(equal=0, different=0)
    for job in plan:
        jobs["native"].append((job, None))
        values = [bill["pence"] for bill in job.bills]
        run.check(all(type(v) is int for v in values), "Ledger amounts must be integer pence")
        first = {}
        for i, j in combinations(range(len(values)), 2):
            kind = "equal" if values[i] == values[j] else "different"
            totals[kind] += 1
            first.setdefault(kind, (i, j))
        for kind, pair in first.items():
            jobs[kind + "_swap"].append((job, pair))
    return jobs, dict(totals)


def capture(job, ledger, pair, clients, observed_first):
    """Check both pages from the same fixture. Only counts and local evidence leave this scope."""
    mode = "native" if pair is None else "exchange"
    table, plain, observed, cells = run.paired(
        clients, ledger, job.page, mode, pair=pair, observed_first=observed_first
    )
    expected = run.visible_rows(ledger, job.page)
    links = [f"?page={n}" for n in (job.page - 1, job.page + 1) if 1 <= n <= job.pages]
    valid = table is not None and table.links == links
    target = expected.copy()
    crossed = 0
    if pair is not None:
        i, j = pair
        target[i] = (expected[i][0], expected[j][1])
        target[j] = (expected[j][0], expected[i][1])
        crossed = sum(cells[a] == ("fail", "wrong_source", b + 1) for a, b in ((i, j), (j, i)))
    return {
        "ledger_match": valid and table.lines == expected,
        "control_match": valid and table.lines == target,
        "missing": table is None,
        "empty": table is not None and not table.lines,
        "cells": tuple(cells),
        "crossed": crossed,
        "plain": plain.selects,
        "observed": observed.selects,
    }


def verdicts(labels):
    counts = Counter(labels)
    return {k: counts[k] for k in ("pass", "fail", "unknown")}


def page_status(row):
    statuses = {s for s, _, _ in row["cells"]}
    if "fail" in statuses:
        return "fail"
    return "pass" if statuses == {"pass"} else "unknown"


def aggregate(first, second):
    run.check(first == second, "Repeated page observations differ")
    cells = [cell for row in first for cell in row["cells"]]
    both = first + second
    delta = [row["observed"] - row["plain"] for row in both]
    return {
        "pages": len(first),
        "expected_rows": len(cells),
        "missing_tables": sum(r["missing"] for r in first),
        "empty_tables": sum(r["empty"] for r in first),
        "pages_matching_ledger": sum(r["ledger_match"] for r in first),
        "pages_matching_planned_display": sum(r["control_match"] for r in first),
        "page_verdicts": verdicts(page_status(r) for r in first),
        "row_verdicts": verdicts(s for s, _, _ in cells),
        "bound_sources": sum(source is not None for _, _, source in cells),
        "confirmed_swapped_cells": sum(row["crossed"] for row in first),
        "failure_reasons": dict(Counter(reason for s, reason, _ in cells if s == "fail")),
        "unknown_reasons": dict(Counter(reason for s, reason, _ in cells if s == "unknown")),
        "sql": {
            "requests_each": len(both),
            "plain_selects": sum(r["plain"] for r in both),
            "observed_selects": sum(r["observed"] for r in both),
            "max_plain_selects": max((r["plain"] for r in both), default=None),
            "max_observed_selects": max((r["observed"] for r in both), default=None),
            "pairs_with_delta": sum(d != 0 for d in delta),
            "total_delta": sum(delta),
            "max_delta": max(delta, default=None),
        },
    }


def replay(store, sample, jobs):
    from integrations.oscar_page.study import accounts

    def visit(observed_first):
        # Independent logins for the plain and observed requests, renewed on every pass.
        sessions = accounts(store, [job for job, _ in jobs])
        rows = []
        for job, pair in jobs:
            clients = tuple(session[job.buyer] for session in sessions)
            rows.append(capture(job, sample.bills[job.buyer], pair, clients, observed_first))
        return rows

    return aggregate(visit(False), visit(True))


def measure(arm=None):
    run.prepare()
    from integrations.oscar_orders.business import Sample
    from integrations.oscar_page.study import open_store, visits

    sample = Sample()
    plan = visits(sample)
    jobs, pairs = schedule(plan)
    store = open_store(sample)
    return {
        "format": "oscar-page-sources-v1",
        "django": version("django"),
        "django_oscar": version("django-oscar"),
        "passes": 2,
        "sample": {
            "buyers": len(sample.bills),
            "orders": len(sample.rows),
            "pages": len(plan),
            "empty_pages": sum(not job.bills for job in plan),
            "single_row_pages": sum(len(job.bills) == 1 for job in plan),
            "later_pages": sum(job.page > 1 for job in plan),
            "within_page_pairs": pairs,
        },
        "arms": {k: replay(store, sample, jobs[k]) for k in ((arm,) if arm else ARMS)},
    }


def encode(data):
    return json.dumps(data, indent=2) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true")
    action.add_argument("--arm", choices=ARMS)
    action.add_argument("--json", action="store_true")
    args = parser.parse_args()
    failure = "Could not replay local pages. Check the checkout, frozen input and pinned versions."
    try:
        data = measure(args.arm)
        if args.check:
            failure = "Fresh observations could not be matched to the aggregate snapshot."
            run.check(encode(data).encode() == OUTPUT.read_bytes(), "Snapshot differs")
    except Exception:  # noqa: BLE001 - never print fixture or renderer exception payloads
        print(failure, file=sys.stderr)
        return 2
    if args.json or args.arm:
        print(encode(data), end="")
    else:
        for arm, row in data["arms"].items():
            print(arm, row["page_verdicts"])
    if args.arm:
        row = data["arms"][args.arm]
        if row["page_verdicts"]["fail"]:
            return 1
        if not row["pages"] or row["page_verdicts"]["unknown"]:
            return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
