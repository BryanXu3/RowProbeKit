"""Compare an approved split with the contributions observed at a final writer."""

from __future__ import annotations

from collections import Counter

from .spec import MAX_FETCHES, Obj, require, valid_id


def _amount(record: Obj, fields: set[str]) -> int:
    require(
        type(record) is dict
        and len(record) == len(fields)
        and all(type(k) is str and k in fields for k in record),
        "Unexpected allocation fields",
    )
    amount = record["amount"]
    require(type(amount) is int and 0 < amount <= 9007199254740991, "Expected positive integer units")
    return amount


def check_allocations(*, expected: list[Obj], outputs: list[Obj]) -> Obj:
    """Reconcile positive integer amounts in a single currency or unit.

    expected contains unique {source, target, amount} cells from independent
    policy. outputs contains all final {target, amount, parts} rows. Each
    part is {source, amount}. Use None for an unbound source or for the whole
    parts list if unobserved. A supplied list claims complete coverage, so
    its sum must equal the row amount. Unknown amounts are a divisible pool
    within their target. We never infer a missing identity from arithmetic.

    Split, merged and reordered rows are equivalent when every target total
    and every source-target sum agrees. Known discrepancies override gaps.
    Evidence gaps alone yield review. Malformed inputs raise InputError.

    The report omits amounts and aliases. pairs follows expected order.
    unexpected, unbalanced and untraced are zero-based output row indexes.
    A matched pair describes the known contribution to that cell only.
    Trust and instrument the actual writer, including any later rewrites.
    """
    require(
        type(expected) is list
        and type(outputs) is list
        and max(len(expected), len(outputs)) <= MAX_FETCHES,
        "Expected bounded lists of allocations and output rows",
    )
    approved = {}
    wanted = Counter()
    for item in expected:
        amount = _amount(item, {"source", "target", "amount"})
        source, target = item["source"], item["target"]
        require(valid_id(source) and valid_id(target), "Expected allocation aliases")
        require((source, target) not in approved, "Duplicate approved allocation")
        approved[source, target] = amount
        wanted[target] += amount

    totals, contributed, hidden = Counter(), Counter(), Counter()
    unexpected, unbalanced, untraced = [], [], []
    remaining = MAX_FETCHES
    for index, row in enumerate(outputs):
        amount = _amount(row, {"target", "amount", "parts"})
        target, parts = row["target"], row["parts"]
        require(valid_id(target), "Expected a target alias")
        totals[target] += amount
        foreign = target not in wanted
        missing = 0
        if parts is None:
            missing = amount
        else:
            require(type(parts) is list and len(parts) <= remaining, "Expected bounded contribution lists")
            remaining -= len(parts)
            subtotal = 0
            for part in parts:
                units = _amount(part, {"source", "amount"})
                source = part["source"]
                require(source is None or valid_id(source), "Expected a source alias or None")
                subtotal += units
                if source is None:
                    missing += units
                elif (source, target) in approved:
                    contributed[source, target] += units
                else:
                    foreign = True
            if subtotal != amount:
                unbalanced.append(index)
        if foreign:
            unexpected.append(index)
        if missing:
            hidden[target] += missing
            untraced.append(index)

    pairs = []
    for pair, amount in approved.items():
        shortfall = amount - contributed[pair]
        if shortfall == 0:
            pairs.append("match")
        elif 0 < shortfall <= hidden[pair[1]]:
            pairs.append("unknown")
        else:
            pairs.append("different")

    codes = []
    if "different" in pairs:
        codes.append("ALLOCATION_MISMATCH")
    if unbalanced:
        codes.append("PART_TOTAL")
    if totals != wanted:
        codes.append("TARGET_TOTAL")
    if unexpected:
        codes.append("UNAPPROVED")
    verdict = "fail" if codes else "review" if untraced else "pass"
    if untraced:
        codes.append("UNKNOWN_SOURCE")
    return {
        "format": "rowprobekit/allocations-v1",
        "verdict": verdict,
        "codes": codes,
        "pairs": pairs,
        "unexpected": unexpected,
        "unbalanced": unbalanced,
        "untraced": untraced,
    }
