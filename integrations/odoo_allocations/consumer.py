"""Local cost-center export and paired checks over normalized Odoo RPC objects."""

from collections import Counter
from copy import deepcopy

from integrations.odoo_allocations.design import APPROVED, CASES, LEDGER, TARGETS, expected
from integrations.odoo_sales.design import require
from rowprobekit import canonical, check_allocations, check_read_scope, observed, ok, selected_row


def write(lines, case):
    """Join by service alias, then bind each term to its actual input at addition."""
    require(case in CASES, "Unknown allocation writer")
    materialized = tuple((line, line["source"]) for line in lines)
    rates = {key: item["north_pct"] for key, item in LEDGER.items()}
    if case in ("swap", "missing"):
        rates["A"], rates["B"] = rates["B"], rates["A"]
    pieces = []
    for line in sorted(lines, key=lambda item: item["source"]):
        key = line["source"]
        if case == "missing" and key in ("A", "B"):
            line = line.copy()
        total = line["total"]
        north = (total * rates[key] + 50) // 100
        south = (total * (100 - rates[key]) + 50) // 100 if case == "round" else total - north
        pieces.extend((("North", line, north), ("South", line, south)))

    def add(target, terms):
        amount, parts = 0, []
        for _, row, units in terms:
            amount += units
            binding = selected_row(materialized, ((row, units),), rendered=units, direct=True)
            parts.append({"source": binding[0] if binding else None, "amount": units})
        return {"target": target, "amount": amount, "parts": parts}

    if case == "split":
        return [add(piece[0], [piece]) for piece in reversed(pieces)]
    return [add(t, (p for p in pieces if p[0] == t)) for t in TARGETS]


def export(lines, case):
    outputs = write(lines, case)
    earlier = None
    if case == "late":
        # An export hook replaces the approved summary after the first observer.
        earlier = deepcopy(outputs)
        outputs[:] = write(lines, "swap")
    return outputs, earlier


def amounts(rows, key):
    totals = Counter()
    for row in rows:
        totals[row[key]] += row["amount"]
    return totals


def checks(approved, attempts):
    first, second = attempts
    require(canonical(first) == canonical(second), "Unstable export across insertion orders")
    reports = [check_allocations(expected=approved, outputs=rows) for rows in attempts]
    require(reports[0] == reports[1], "Unstable allocation decision")
    memberships = []
    for target in TARGETS:
        slots = []
        for rows in attempts:
            keys = [p["source"] for row in rows if row["target"] == target for p in row["parts"]]
            slots.append(observed(ok({}), keys))
        memberships.append(check_read_scope(slots, required=list(LEDGER))["verdict"])
    parts = [part for row in first for part in row["parts"]]
    totals = amounts(parts, "source")
    return {
        "outputs": first,
        "checks": {
            "centers": "pass" if amounts(first, "target") == amounts(approved, "target") else "fail",
            "membership": next(v for v in ("fail", "review", "pass") if v in memberships),
            "sources": "review"
            if None in totals
            else "pass"
            if totals == amounts(approved, "source")
            else "fail",
        },
        "report": reports[0],
    }


def by_price(run):
    readings = [run["baseline"]]
    for edit in run["edits"]:
        require(canonical(edit["restored"]) == canonical(run["baseline"]), "Unrestored price")
        readings.append(edit["changed"])
    items = {}
    for reading in readings:
        lines = reading["lines"]
        require(sorted(line["source"] for line in lines) == list(LEDGER), "Unexpected RPC sources")
        price = next(line["unit"] for line in lines if line["source"] == "A")
        require(price not in items, "Duplicate price state")
        items[price] = reading
    require(items.keys() == APPROVED.keys(), "Unexpected prices")
    return items


def score(runs):
    require([run["direction"] for run in runs] == ["forward", "reverse"], "Expected two Sales passes")
    trials = [by_price(run) for run in runs]
    prices = {}
    for unit in APPROVED:
        reads = [trial[unit] for trial in trials]
        normalized = [{**r, "lines": sorted(r["lines"], key=lambda item: item["source"])} for r in reads]
        require(canonical(normalized[0]) == canonical(normalized[1]), "Unstable RPC quotation")
        approved = expected(unit)
        cases = {}
        for case in CASES:
            outputs, earlier = zip(*(export(r["lines"], case) for r in reads), strict=True)
            item = checks(approved, outputs)
            if case == "late":
                item["before"] = checks(approved, earlier)
            cases[case] = item
        prices[str(unit)] = {"quote": normalized[0], "expected": approved, "cases": cases}
    return {"format": "rowprobekit/odoo-allocations-v1", "prices": prices}
