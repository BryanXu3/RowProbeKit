"""Compare three ordinary projections of the same customer history with real item counts."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from itertools import permutations
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from integrations.oscar_orders.business import Sample, ensure
from integrations.oscar_orders.study import write_new
from rowprobekit import EXIT, canonical, load, loads

from .contents import OrderTable, verify_html
from .measure import fixed_plan
from .study import ROOT, SIZE, _checks, _measure, accounts, counters, visits
from .units import units

PROTOCOL = "36936cea43a25ea30fc758a71b9bd6c8ce3ccb3d0d41eb5aa401b319329d678d"
FORMAT = "rowprobekit/order-columns-v1"
METHODS = ("original", "batched", "lean")
ORDER = list(map(list, permutations(METHODS)))
NEEDED = ("id", "order_id", "quantity")
# Compare actual cursor names with the pinned local model, without shipping a Django dependency.
FULL = tuple(
    """id order_id partner_id partner_name partner_sku partner_line_reference partner_line_notes
stockrecord_id product_id title upc quantity line_price_incl_tax line_price_excl_tax
line_price_before_discounts_incl_tax line_price_before_discounts_excl_tax unit_price_incl_tax
unit_price_excl_tax tax_code status num_allocated allocation_cancelled""".split()
)


class ItemTable(OrderTable):
    def __init__(self):
        super().__init__()
        self.totals = []

    def handle_endtag(self, tag):
        if self.inside and tag == "tr" and self.row:
            ensure(len(self.row) == 4, "Missing item count cell")
            self.totals.append(self.row[1].strip())
        super().handle_endtag(tag)


def verify_items(job, page, amounts):
    verify_html(page, job.bills, job.page, job.pages)
    table = ItemTable()
    table.feed(page.html)
    table.close()
    expected = [str(sum(amounts[k])) for k in job.current]
    ensure(table.totals == expected, "Displayed quantities differ")


def _observation(job, page, amounts, method):
    ensure(page.delivered == job.current, "Order delivery differs")
    ensure(page.order_selects == 2 and page.count_selects == 1, "Unexpected history queries")
    lines = len(job.current) if method == "original" else 1
    ensure(page.line_selects == lines, "Unexpected detail query count")
    columns = NEEDED if method == "lean" else FULL
    ensure(
        len(page.line_columns) == len(columns) and set(page.line_columns) == set(columns),
        "Different projection",
    )
    expected = Counter((k, value) for k in job.current for value in amounts[k])
    ensure(
        all(type(value) is int for _, value in page.line_rows) and Counter(page.line_rows) == expected,
        "Delivered order or line quantity differs",
    )


def _get(store, plan, sessions, method, trace):
    return [
        [store.page(clients[job.buyer], job.page, method=method, trace=trace) for job in plan]
        for clients in sessions
    ]


def evaluate(store, plan, amounts, method):
    ensure(method in METHODS, "Unknown method")
    responses = _get(store, plan, accounts(store, plan), method, True)
    outcomes = counters(["orders", "columns"])
    counts = _measure(responses)
    rows = cells = items = 0
    for job, a, b in zip(plan, *responses, strict=True):
        for page in (a, b):
            verify_items(job, page, amounts)
            _observation(job, page, amounts, method)
            rows += len(page.line_rows)
            cells += len(page.line_rows) * len(page.line_columns)
            items += sum(x[1] for x in page.line_rows)
        # A separate use of the same two-attempt set check, with column names as tokens.
        _checks(outcomes, "columns", (a.line_columns, b.line_columns), NEEDED)
        _checks(outcomes, "orders", ([k for k, _ in p.line_rows] for p in (a, b)), job.current)
    return {
        **counts,
        "columns": len(responses[0][0].line_columns),
        "detail_rows": rows,
        "detail_cells": cells,
        "items": items,
        "checks": {key: dict(row) for key, row in outcomes.items()},
    }


def _scope():
    ensure(sha256((ROOT / "FIELDS.md").read_bytes()).hexdigest() == PROTOCOL, "Field study changed")


def _totals(plan, amounts):
    orders = [k for job in plan for k in job.current]
    return {
        "protocol": PROTOCOL,
        "pages": len(plan),
        "customers": len({x.buyer for x in plan}),
        "orders": len(orders),
        "lines": sum(len(amounts[k]) for k in orders),
        "items": sum(sum(amounts[k]) for k in orders),
    }


def validate_comparison(data, plan=None, amounts=None):
    _scope()
    totals = _totals(visits(Sample()) if plan is None else plan, units() if amounts is None else amounts)
    n = totals["pages"]
    methods = {}
    pages = 2 * n
    orders = 2 * totals["orders"]
    detail = 2 * totals["lines"]
    yes = {"pass": n, "fail": 0, "review": 0}
    no = {"pass": 0, "fail": n, "review": 0}
    for name in METHODS:
        statements = orders if name == "original" else pages
        width = len(NEEDED) if name == "lean" else len(FULL)
        methods[name] = {
            "requests": pages,
            "delivered": orders,
            "order_selects": pages * 2,
            "count_selects": pages,
            "selects": 12 * pages + statements,
            "line_selects": statements,
            "detail_rows": detail,
            "items": totals["items"] * 2,
            "columns": width,
            "detail_cells": width * detail,
            "checks": {"orders": yes, "columns": yes if name == "lean" else no},
        }
    ensure(canonical(data) == canonical({**totals, "methods": methods}), "Field comparison changed")
    return data


def compare(store, plan, amounts):
    methods = {method: evaluate(store, plan, amounts, method) for method in METHODS}
    return validate_comparison({**_totals(plan, amounts), "methods": methods}, plan, amounts)


def _timing(sample, amounts, samples):
    ensure(set(samples) == set(METHODS), "Unexpected methods")
    for values in samples.values():
        ensure(
            type(values) is list
            and len(values) == len(ORDER)
            and all(type(x) is int and x > 0 for x in values),
            "Invalid timing sample",
        )
    differences = {}
    for k in METHODS[1:]:
        diff = [b - a for a, b in zip(samples["original"], samples[k], strict=True)]
        differences[k] = {"min": min(diff), "median": round(median(diff)), "max": max(diff)}
    return {
        **_totals(fixed_plan(sample), amounts),
        "order": ORDER,
        "samples_ns": samples,
        "median_ns": {k: round(median(v)) for k, v in samples.items()},
        "delta_ns": differences,
    }


def validate_timing(data):
    _scope()
    ensure(
        canonical(data) == canonical(_timing(Sample(), units(), data["samples_ns"])),
        "Field benchmark changed",
    )
    return data


def benchmark(store, sample, amounts):
    plan = fixed_plan(sample)
    times = {name: [] for name in METHODS}
    for i, methods in enumerate([METHODS, *ORDER]):
        for name in methods:
            clients = accounts(store, plan)
            start = perf_counter_ns()
            pages = _get(store, plan, clients, name, False)
            tick = perf_counter_ns() - start
            for responses in pages:
                for page, job in zip(responses, plan, strict=True):
                    verify_items(job, page, amounts)
            if i:
                times[name].append(tick)
    return validate_timing(_timing(sample, amounts, times))


def receipt(method, record):
    """A single policy decision. Archive reproduction and policy satisfaction have different exits."""
    ensure(method in METHODS, "Unknown view")
    checks = record["checks"]
    ensure(set(checks) == {"columns", "orders"}, "Incomplete gate")
    ensure(
        type(record["requests"]) is int and record["requests"] > 0 and record["requests"] % 2 == 0,
        "Invalid visits",
    )
    pages = record["requests"] // 2
    for group in checks.values():
        ensure(
            set(group) == set(EXIT)
            and all(type(n) is int and n >= 0 for n in group.values())
            and sum(group.values()) == pages,
            "Bad policy totals",
        )
    verdict = (
        "fail"
        if any(v["fail"] for v in checks.values())
        else "review"
        if any(v["review"] for v in checks.values())
        else "pass"
    )
    return {
        "format": FORMAT,
        "protocol": PROTOCOL,
        "method": method,
        "pages": pages,
        "attempts": 2,
        "required_columns": list(NEEDED),
        "totals": record,
        "verdict": verdict,
    }


def verify_file(path, result):
    ensure(path.is_file() and not path.is_symlink(), "Expected a local receipt")
    with path.open("rb") as f:
        raw = f.read(65537)
    ensure(len(raw) <= 65536 and canonical(loads(raw)) == canonical(result), "Different local replay")


def execute(args):
    from .line_store import open_store

    _scope()
    sample = Sample()
    amounts = units()
    buyers = None
    if args.demo:
        buyers = [min(sample.bills, key=lambda b: (-len(sample.bills[b]), b))]
    plan = visits(sample, buyers)
    keys = {k for job in plan for k in job.current}
    rows = sorted((r for r in sample.rows if r["order"] in keys), key=lambda r: r["minute"])
    store = open_store(rows, {key: amounts[key] for key in keys})
    ensure(store.page_size == SIZE, "Page length changed")
    if args.case:
        report = receipt(args.case, evaluate(store, plan, amounts, args.case))
        if args.verify:
            verify_file(args.verify, report)
        return report
    if args.benchmark:
        return benchmark(store, sample, amounts)
    data = compare(store, plan, amounts)
    if args.check:
        ensure(canonical(data) == canonical(load(ROOT / "fields.json")), "Stored figures differ")
    return data


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    goal = cli.add_mutually_exclusive_group(required=True)
    goal.add_argument("--demo", action="store_true", help="One customer with two pages")
    goal.add_argument("--write", type=Path, help="Write the full comparison to a new file")
    goal.add_argument("--check", action="store_true", help="Reproduce the comparison of all three methods")
    goal.add_argument("--benchmark", action="store_true", help="Time six matched rounds without tracing")
    goal.add_argument(
        "--case", choices=METHODS, help="Run a single view and use the three-column policy as the gate"
    )
    io = cli.add_mutually_exclusive_group()
    io.add_argument("--out", type=Path, help="New receipt for --case or new timing output for --benchmark")
    io.add_argument(
        "--verify", type=Path, help="Reproduce a downloaded --case receipt, then exit with its verdict"
    )
    cli.add_argument("--json", action="store_true", help="Print a single JSON receipt with --case")
    args = cli.parse_args()
    path = args.out or args.write
    if args.out and not (args.benchmark or args.case):
        cli.error("--out requires --benchmark or --case")
    if (args.json or args.verify) and not args.case:
        cli.error("--verify and --json require --case")
    if path and (path.exists() or path.is_symlink()):
        cli.error("Choose a new file")
    try:
        result = execute(args)
        if path:
            write_new(path, result)
    except Exception:  # noqa: BLE001 - local database, request and template text is private.
        cli.error("Local projection replay failed. Check the environment, quantities and archive.")
    if args.case:
        if args.json:
            print(json.dumps(result, sort_keys=True))
        else:
            if args.verify:
                print("OK · downloaded receipt reproduced")
            row = result["totals"]
            print(f"{args.case} · {result['pages']} pages · {row['detail_rows']} detail rows in two passes")
            print(f"Order scope · {row['checks']['orders']['pass']} passed")
            print(f"Projection · {row['columns']} columns fetched · {len(NEEDED)} permitted")
            print("Policy · " + result["verdict"].upper())
        return EXIT[result["verdict"]]
    print(json.dumps(result, sort_keys=True))
    if not args.benchmark:
        print("OK · Orders, quantities, totals and projected column sets reproduced for each method.")


if __name__ == "__main__":
    raise SystemExit(main())
