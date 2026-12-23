"""Return one item total per visible order and check both the HTML and the actual groups fetched."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from integrations.oscar_orders.business import Sample, ensure
from integrations.oscar_orders.study import write_new
from rowprobekit import EXIT, canonical, check_read_scope, load, observed, ok

from .contents import verify_html
from .fields import ItemTable, verify_file
from .study import ROOT, SIZE, _measure, accounts, visits
from .units import units

PROTOCOL = "34b93a74ccbeab6e54fc052c7627a9700607edfca488eba48c455c8e15ebbb06"
FORMAT = "rowprobekit/order-totals-v1"
METHODS = ("sum", "count", "history")
COLUMNS = ("order_id", "units")
# An illustrative, post-hoc invoice with two lines and a second history page.
EXAMPLE = "o00220"


def inspect(job, page, quantities):
    """Score a response without knowing which view generated it."""
    verify_html(page, job.bills, job.page, job.pages)
    ensure(page.delivered == job.current, "Unexpected order delivery")
    ensure(page.order_selects == 2 and page.count_selects == 1, "Unexpected header reads")
    ensure(page.line_selects == 1 and page.line_columns == COLUMNS, "Unexpected group query")
    groups = dict(page.line_rows)
    ensure(groups and len(groups) == len(page.line_rows), "Empty or duplicate groups")
    ensure(
        all(k in quantities and type(v) is int and v > 0 for k, v in groups.items()),
        "Unrecognised group or value",
    )
    table = ItemTable()
    table.feed(page.html)
    table.close()
    displayed = dict(zip(job.current, table.totals, strict=True))
    wrong = {k for k, total in displayed.items() if total != str(sum(quantities[k]))}
    incorrect = {k for k, value in groups.items() if value != sum(quantities[k])}
    return groups, wrong, incorrect


def score(plan, responses, quantities):
    ensure(len(responses) == 2, "Expected two passes")
    display_fail = scope_fail = rows = extra = bad_groups = 0
    incorrect_orders = set()
    for job, first, second in zip(plan, *responses, strict=True):
        observations = []
        discrepancies = set()
        for page in first, second:
            groups, wrong, incorrect = inspect(job, page, quantities)
            observations.append(observed(ok({}), list(groups)))
            rows += len(groups)
            extra += len(groups.keys() - set(job.current))
            bad_groups += len(incorrect)
            discrepancies.update(wrong)
        scope = check_read_scope(observations, required=list(job.current))
        ensure(scope["verdict"] != "review", "Incomplete group evidence")
        scope_fail += scope["verdict"] == "fail"
        display_fail += bool(discrepancies)
        incorrect_orders.update(discrepancies)
    return {
        **_measure(responses),
        "groups": rows,
        "cells": rows * len(COLUMNS),
        "outside": extra,
        "wrong_groups": bad_groups,
        "wrong_orders": len(incorrect_orders),
        "display_fail": display_fail,
        "scope_fail": scope_fail,
    }


def expected(plan, quantities, method):
    """Derive the study's reference counts from the ledger, without a database or browser."""
    ensure(method in METHODS, "Unknown view")
    orders = {k for job in plan for k in job.current}
    ensure(len(orders) == sum(len(job.current) for job in plan), "Overlapping pages")
    affected = {k for k in orders if method == "count" and any(x > 1 for x in quantities[k])}
    more = [job for job in plan if method == "history" and job.pages > 1]
    extra = 2 * sum(len(job.current) * (job.pages - 1) for job in more)
    pages = 2 * len(plan)
    groups = 2 * len(orders) + extra
    return {
        "requests": pages,
        "selects": pages * 13,
        "order_selects": pages * 2,
        "count_selects": pages,
        "line_selects": pages,
        "delivered": len(orders) * 2,
        "groups": groups,
        "cells": groups * 2,
        "outside": extra,
        "wrong_groups": len(affected) * 2,
        "wrong_orders": len(affected),
        "display_fail": sum(bool(affected.intersection(j.current)) for j in plan),
        "scope_fail": len(more),
    }


def check_rules():
    ensure(sha256((ROOT / "ROLLUP.md").read_bytes()).hexdigest() == PROTOCOL, "Changed study")


def example(plan, responses):
    """Read the teaching example back from the two observed requests, independently of scoring."""
    pos = next(i for i, job in enumerate(plan) if EXAMPLE in job.current)
    job = plan[pos]
    copies = []
    for attempt in responses:
        page = attempt[pos]
        table = ItemTable()
        table.feed(page.html)
        table.close()
        copies.append(
            {
                "shown": int(table.totals[job.current.index(EXAMPLE)]),
                "fetched": len(page.line_rows),
                "used": dict(page.line_rows)[EXAMPLE],
            }
        )
    ensure(len(copies) == 2 and copies[0] == copies[1], "Unstable example")
    return copies[0]


def validate(data):
    check_rules()
    plan, quantities = visits(Sample()), units()
    reference = {k: expected(plan, quantities, k) for k in METHODS}
    job = next(j for j in plan if EXAMPLE in j.current)
    current = len(job.current)
    total = sum(quantities[EXAMPLE])
    lines = len(quantities[EXAMPLE])
    history = sum(len(j.current) for j in plan if j.buyer == job.buyer)
    illustration = {
        "sum": {"shown": total, "fetched": current, "used": total},
        "count": {"shown": lines, "fetched": current, "used": lines},
        "history": {"shown": total, "fetched": history, "used": total},
    }
    target = {"protocol": PROTOCOL, "methods": reference, "example": illustration}
    ensure(canonical(data) == canonical(target), "Changed totals")
    return data


def receipt(method, record):
    ensure(method in METHODS, "Unknown view")
    failure = any(record[k] for k in ("scope_fail", "display_fail", "wrong_groups"))
    return {
        "format": FORMAT,
        "protocol": PROTOCOL,
        "method": method,
        "attempts": 2,
        "pages": record["requests"] // 2,
        "totals": record,
        "verdict": "fail" if failure else "pass",
    }


def execute(args):
    from .rollup_store import open_store

    check_rules()
    sample = Sample()
    quantities = units()
    buyers = [min(sample.bills, key=lambda b: (-len(sample.bills[b]), b))] if args.demo else None
    plan = visits(sample, buyers)
    ids = {k for job in plan for k in job.current}
    rows = sorted((row for row in sample.rows if row["order"] in ids), key=lambda row: row["minute"])
    store = open_store(rows, {k: quantities[k] for k in ids})
    ensure(store.page_size == SIZE, "Unexpected page length")
    if args.benchmark:
        from .rollup_cost import measure, validate_timing

        timing = measure(store, sample, quantities)
        validate_timing(timing)
        return timing
    results, illustration = {}, {}
    for method in (args.case,) if args.case else METHODS:
        responses = [
            [store.page(sessions[job.buyer], job.page, method=method) for job in plan]
            for sessions in accounts(store, plan)
        ]
        results[method] = score(plan, responses, quantities)
        if not (args.case or args.demo):
            illustration[method] = example(plan, responses)
    if args.case:
        decision = receipt(args.case, results[args.case])
        if args.verify:
            verify_file(args.verify, decision)
        return decision
    for key, value in results.items():
        ensure(value == expected(plan, quantities, key), "Group count differs")
    result = {"protocol": PROTOCOL, "methods": results}
    if not args.demo:
        result["example"] = illustration
        validate(result)
    if args.check:
        ensure(
            canonical(result) == canonical(validate(load(ROOT / "rollup.json"))), "Stored result differs"
        )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--demo", action="store_true", help="Check the most populated account")
    action.add_argument("--check", action="store_true", help="Reproduce all three outcomes")
    action.add_argument(
        "--case", choices=METHODS, help="Use the selected view's business verdict as exit code"
    )
    action.add_argument(
        "--benchmark", action="store_true", help="Six paired timing batches of lean and sum"
    )
    action.add_argument("--write", type=Path, help="Save a fresh full comparison")
    io = parser.add_mutually_exclusive_group()
    io.add_argument("--out", type=Path, help="New timing or decision file")
    io.add_argument("--verify", type=Path, help="Reproduce a downloaded decision, retaining its exit code")
    parser.add_argument("--json", action="store_true", help="Print machine-readable output")
    args = parser.parse_args()
    if args.verify and not args.case:
        parser.error("--verify requires --case")
    if args.out and not (args.case or args.benchmark):
        parser.error("--out requires --case or --benchmark")
    path = args.out or args.write
    if path and (path.exists() or path.is_symlink()):
        parser.error("Choose a new file")
    try:
        result = execute(args)
        if path:
            write_new(path, result)
    except Exception:  # noqa: BLE001 - keep application data and database errors out of receipts
        parser.error("Recheck setup, local traces and comparison file. No business decision available.")
    if args.json or args.benchmark:
        print(json.dumps(result, sort_keys=True))
    else:
        if args.verify:
            print("OK · downloaded receipt reproduced")
        reports = {args.case: result["totals"]} if args.case else result["methods"]
        for k, r in reports.items():
            print(
                f"{k} · {r['requests'] // 2} pages · {r['wrong_orders']} incorrect item counts · "
                f"{r['scope_fail']} pages outside scope · {r['groups']} groups delivered in two passes · "
                f"{receipt(k, r)['verdict'].upper()}"
            )
    return EXIT[result["verdict"]] if args.case else 0


if __name__ == "__main__":
    raise SystemExit(main())
