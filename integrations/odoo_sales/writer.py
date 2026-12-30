"""Local consumer of normalized RPC rows. None of the substitutions run inside Odoo."""

from rowprobekit import selected_row

CASES = ("native", "sum", "swap", "mix", "unequal")


def emit(available, inputs, keep):
    """Capture actual objects at addition time. A detached copy has no binding."""
    if not keep:
        return {"cents": sum(row["cents"] for row in inputs), "sources": None}
    materialized = tuple((row, row["id"]) for row in available)
    terms = []
    total = 0
    for row in inputs:
        cents = row["cents"]
        total += cents
        terms.append((row, cents))
    bound = [selected_row(materialized, (term,), rendered=term[1], direct=True) for term in terms]
    return {"cents": total, "sources": [None if token is None else token[0] for token in bound]}


def project(orders, lines):
    grouped = {order["id"]: [] for order in orders}
    for line in lines:
        grouped[line["parent"]].append(line)
    for items in grouped.values():
        items.sort(key=lambda row: row["slot"])

    # Page input order comes from the RPC labels. These positions are fixed before edits.
    result = {}
    for case in CASES:
        bundles = [grouped[order["id"]].copy() for order in orders]
        if case in ("swap", "unequal"):
            other = 1 if case == "swap" else 2
            bundles[0], bundles[other] = bundles[other], bundles[0]
        if case == "mix":
            bundles[0][2], bundles[1][2] = bundles[1][2], bundles[0][2]
        output = {}
        for order, items in zip(orders, bundles, strict=True):
            if case == "native":
                cell = {"kept": emit(orders, [order], True)}
            else:
                cell = {"kept": emit(lines, items, True), "scalar": emit(lines, items, False)}
            output[order["id"]] = cell
        result[case] = output
    return result
