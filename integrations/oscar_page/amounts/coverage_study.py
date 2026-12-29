"""Paired Oscar replays of every equal-value source map on the pinned ledger."""

import argparse
import json
import sys
from collections import Counter
from dataclasses import dataclass, replace
from importlib.metadata import version
from math import prod
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from integrations.oscar_page.amounts import coverage_plan as plan
from integrations.oscar_page.amounts import run

OUTPUT = Path(__file__).with_name("coverage.json")


@dataclass(frozen=True, repr=False)
class Observation:
    cells: tuple
    erased: dict
    plain: int
    observed: int


def capture(job, ledger, clients, sources, observed_first):
    """Erase one real amount event at a time, keeping the response and receipt fixed."""
    blocks = plan.groups(bill["pence"] for bill in job.bills)
    erased = {}

    def assess(response, table, page, bills, receipt, trace):
        args = response, table, page, bills, receipt
        complete = tuple(run.assess(*args, trace))
        for slot in plan.plans(blocks)["all"]:
            events = trace.cells.copy()
            events.pop((slot, "amount"), None)
            result = tuple(run.assess(*args, replace(trace, cells=events)))
            expected = list(complete)
            expected[slot] = ("unknown", "event_count", None)
            run.check(result == tuple(expected), "Event loss must stay local")
            erased[slot] = result
        return complete

    table, plain, observed, cells = run.paired(
        clients,
        ledger,
        job.page,
        "mapping" if sources is not None else "native",
        observed_first=observed_first,
        source_map=sources,
        assessor=assess,
    )
    links = [f"?page={n}" for n in (job.page - 1, job.page + 1) if 1 <= n <= job.pages]
    run.check(
        table and table.links == links and table.lines == run.visible_rows(ledger, job.page),
        "Unexpected order labels, values or links",
    )
    expected = range(len(job.bills)) if sources is None else sources
    run.check(
        cells
        == tuple(
            ("pass", "bound", j + 1) if i == j else ("fail", "wrong_source", j + 1)
            for i, j in enumerate(expected)
        ),
        "Unconfirmed source map",
    )
    return Observation(cells, erased, plain.selects, observed.selects)


def replay(store, sample, jobs, observed_first):
    from integrations.oscar_page.study import accounts

    sessions = accounts(store, [job for job, _ in jobs])
    return [
        capture(
            job, sample.bills[job.buyer], tuple(s[job.buyer] for s in sessions), sources, observed_first
        )
        for job, sources in jobs
    ]


def mismatches(cells, selected):
    return {i for i in selected if cells[i][0] == "fail"}


def summarize(pages, model):
    results = {
        key: Counter(rows=0, detected=0, located_cells=0, loss_trials=0, loss_unknown=0, robust=0)
        for key in plan.PLANS
    }
    faults = []
    cells = 0
    for values, variants in pages:
        blocks = plan.groups(values)
        chosen = plan.plans(blocks)
        selected = [r for m, r in variants if model == "reuse" or len(set(m)) == len(m)]
        run.check(len(selected) == plan.count(blocks, model), "Incomplete page schedule")
        faults.append([mismatches(r.cells, chosen["all"]) for r in selected])
        cells += sum(len(r.cells) for r in selected)
        for key, slots in chosen.items():
            row = results[key]
            row["rows"] += len(slots)
            for record in selected:
                found = mismatches(record.cells, slots)
                # One deletion per trial. A surviving failure takes precedence over an unknown.
                unresolved = sum(not mismatches(record.erased[i], slots) for i in slots)
                row.update(
                    detected=bool(found),
                    located_cells=len(found),
                    loss_trials=len(slots),
                    loss_unknown=unresolved,
                    robust=bool(slots) and unresolved == 0,
                )
    sizes = Counter(len(changed) for page in faults for changed in page)
    return {
        "variants": sum(map(len, faults)),
        "whole_ledger_combinations": prod(len(page) + 1 for page in faults) - 1,
        "rows_rendered": cells,
        "wrong_cells": sum(k * v for k, v in sizes.items()),
        "by_wrong_cells": {str(k): sizes[k] for k in sorted(sizes)},
        "plans": results,
        "best": plan.frontier(faults),
        "best_after_loss": plan.frontier(faults, one_loss=True),
    }


def measure():
    run.prepare()
    from integrations.oscar_orders.business import Sample
    from integrations.oscar_page.study import open_store, visits

    sample = Sample()
    schedule = visits(sample)
    values = [tuple(b["pence"] for b in job.bills) for job in schedule]
    maps = [list(plan.assignments(page, "reuse")) for page in values]
    run.check(all(len(set(options)) == len(options) for options in maps), "Duplicate source mapping")
    jobs = [(job, None) for job in schedule]
    jobs.extend((job, m) for job, options in zip(schedule, maps, strict=True) for m in options)
    store = open_store(sample)
    first, second = (replay(store, sample, jobs, order) for order in (False, True))
    run.check(first == second, "Paired passes differ")
    variants = iter(first[len(schedule) :])
    pages = [
        (page, [(m, next(variants)) for m in options]) for page, options in zip(values, maps, strict=True)
    ]
    both = first + second
    profile = Counter(len(plan.groups(page)) for page in values)
    return {
        "format": "oscar-source-coverage-v1",
        "django": version("django"),
        "django_oscar": version("django-oscar"),
        "passes": 2,
        "ledger": {
            "pages": len(schedule),
            "orders": len(sample.rows),
            "pages_by_repeated_groups": {str(k): profile[k] for k in sorted(profile)},
            "largest_group": max(len(block) for page in values for block in plan.groups(page)),
        },
        "replay": {
            "tables_matching_ledger": len(first),
            "bound_cells": sum(len(r.cells) for r in first),
            "single_event_erasures": sum(len(r.erased) for r in first),
            "unknown_cells_after_erasures": sum(
                status == "unknown" for r in first for cells in r.erased.values() for status, _, _ in cells
            ),
            "requests_each": len(both),
            "plain_selects": sum(r.plain for r in both),
            "observed_selects": sum(r.observed for r in both),
            "pairs_with_delta": sum(r.plain != r.observed for r in both),
        },
        "models": {model: summarize(pages, model) for model in plan.MODELS},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true")
    action.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        data = measure()
        encoded = json.dumps(data, indent=2) + "\n"
        if args.check:
            run.check(OUTPUT.read_bytes() == encoded.encode(), "Snapshot differs")
    except Exception:  # noqa: BLE001 - avoid exposing fixture data or renderer errors
        print(
            "Could not verify the local Oscar source maps. Check pinned inputs and versions.",
            file=sys.stderr,
        )
        return 2
    if args.json:
        print(encoded, end="")
    else:
        print("Verified native pages and equal-value variants", data["replay"]["tables_matching_ledger"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
