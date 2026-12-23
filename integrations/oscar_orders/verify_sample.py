"""Independent replay of the fixed Online Retail sample. No application or extractor imports.

Call verify(zip_path, decoded_sample) or verify_windows(zip_path, windows).
Only the supplied ZIP is read. The public functions return aggregate counts.
"""

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
from itertools import combinations
from pathlib import Path
from zipfile import ZipFile

from openpyxl import load_workbook

_DIGEST = "f5385cbb54bbebf7196389109c6b0621faab0c304e3702548165e71c84aede8b"
_COLUMNS = (
    "InvoiceNo",
    "StockCode",
    "Description",
    "Quantity",
    "InvoiceDate",
    "UnitPrice",
    "CustomerID",
    "Country",
)


@dataclass
class _Bill:
    buyer: str
    minute: datetime
    pence: int = 0
    bad_buyer: bool = False
    bad_time: bool = False
    bad_line: bool = False
    has_subminute: bool = False


def _sales(source):
    raw = source.read_bytes()
    if sha256(raw).hexdigest() != _DIGEST:
        raise ValueError("UCI ZIP digest mismatch")
    with ZipFile(BytesIO(raw)) as archive:
        book = load_workbook(BytesIO(archive.read("Online Retail.xlsx")), read_only=True, data_only=True)
    bills = {}
    lines = missing = 0
    try:
        rows = book.worksheets[0].values
        if next(rows) != _COLUMNS:
            raise ValueError("Unexpected first sheet header")
        for number, _, _, quantity, stamp, price, customer, _ in rows:
            lines += 1
            missing += customer is None
            # The pinned sheet contains integer customers (or blanks), integer
            # quantities and timestamps already resolved to whole minutes.
            minute = stamp.replace(second=0, microsecond=0)
            buyer = str(customer)
            key = str(number)
            if key not in bills:
                bills[key] = _Bill(buyer, minute)
            bill = bills[key]
            bill.bad_buyer |= buyer != bill.buyer
            bill.bad_time |= minute != bill.minute
            bill.has_subminute |= stamp != minute
            exact = Decimal(str(price)) * 100
            penny = round(exact)
            # On this source the smallest nonzero residual is 0.1 pence.
            if (
                type(quantity) is not int
                or quantity <= 0
                or penny <= 0
                or abs(exact - penny) > Decimal("0.000001")
            ):
                bill.bad_line = True
            else:
                bill.pence += quantity * penny  # Include duplicate lines.
    finally:
        book.close()

    sales = defaultdict(list)
    subminute = 0
    stats = {
        "lines": lines,
        "lines_without_buyer": missing,
        "invoices": len(bills),
        "removed_non_sale": 0,
        "removed_buyer": 0,
        "removed_time": 0,
        "removed_price": 0,
    }
    # Only the first exclusion counts when an invoice fails several checks.
    for key, bill in bills.items():
        if not re.fullmatch("[0-9]{6}", key):
            stats["removed_non_sale"] += 1
        elif bill.bad_buyer or not re.fullmatch("[0-9]{5}", bill.buyer):
            stats["removed_buyer"] += 1
        elif bill.bad_time:
            stats["removed_time"] += 1
        elif bill.bad_line:
            stats["removed_price"] += 1
        else:
            sales[bill.buyer].append((bill.minute, bill.pence))
            subminute += bill.has_subminute
    stats.update(accepted_invoices=sum(map(len, sales.values())), buyers_with_sale=len(sales))
    return sales, stats, subminute


def _select(source):
    sales, stats, subminute = _sales(source)
    single = tied = 0
    histories = {}
    for buyer, bills in sales.items():
        if len(bills) == 1:
            single += 1
        elif len({stamp for stamp, _ in bills}) < len(bills):
            tied += 1
        else:
            histories[buyer] = sorted(bills, reverse=True)
    stats.update(
        single_invoice=single,
        tied_time=tied,
        eligible_buyers=len(histories),
        eligible_invoices=sum(map(len, histories.values())),
    )
    ranked = sorted(histories, key=lambda b: sha256(("oscar-order-v1/" + b).encode()).digest())
    regular = list(zip(ranked[:128:2], ranked[1:128:2], strict=False))
    by_amount = defaultdict(list)
    for buyer in ranked[128:]:
        by_amount[histories[buyer][0][1]].append(buyer)
    # Buckets are first encountered in the hash order of their first member.
    ties = [bucket for bucket in by_amount.values() if len(bucket) >= 2]
    matched = [(bucket[0], bucket[1]) for bucket in ties[:24]]
    selected = {b for pair in regular + matched for b in pair}
    stats.update(
        tied_latest_values_outside_regular=len(ties),
        buyers_in_those_ties=sum(map(len, ties)),
        regular_equal=sum(histories[a][0][1] == histories[b][0][1] for a, b in regular),
    )
    return histories, ranked, regular, matched, selected, stats, subminute


def _rebuild(source):
    histories, ranked, regular, matched, selected, stats, _ = _select(source)
    rotated = []
    if len(matched) >= 2:
        rotated = [(a, b) for (a, _), (_, b) in zip(matched, matched[1:] + matched[:1], strict=False)]

    # Serialization conventions inferred from sample.json. Buyer aliases follow
    # global hash rank among selected buyers. Order aliases run newest first.
    names = {b: f"b{i:04d}" for i, b in enumerate((b for b in ranked if b in selected), 1)}
    orders = []
    for buyer, alias in names.items():
        history = histories[buyer]
        for offset, (_, amount) in enumerate(history):
            orders.append(
                {
                    "buyer": alias,
                    "minute": len(history) - offset,
                    "order": f"o{len(orders) + 1:05d}",
                    "pence": amount,
                }
            )
    cohorts = {
        group: [[names[a], names[b]] for a, b in pairs]
        for group, pairs in (("regular", regular), ("matched", matched), ("rotated", rotated))
    }
    stats.update(sample_buyers=len(names), sample_orders=len(orders))
    return {"source": _DIGEST, "cohorts": cohorts, "orders": orders, "stats": stats}


def _compare(expected, observed, path="sample"):
    """Strict JSON structure and scalar types. Never include observed data in errors."""
    if type(expected) is not type(observed):
        raise ValueError(f"{path} type mismatch")
    if isinstance(expected, dict):
        if expected.keys() != observed.keys():
            raise ValueError(f"{path} fields mismatch")
        for key, value in expected.items():
            _compare(value, observed[key], f"{path}.{key}")
    elif isinstance(expected, list):
        if len(expected) != len(observed):
            raise ValueError(f"{path} length mismatch")
        for index, value in enumerate(expected):
            _compare(value, observed[index], f"{path}[{index}]")
    elif expected != observed:
        raise ValueError(f"{path} value mismatch")


def verify(source: Path, sample: dict) -> dict:
    """Raise ValueError on any mismatch, otherwise return verified aggregate counts."""
    replay = _rebuild(source)
    _compare(replay, sample)
    stats = replay["stats"]
    return {
        "source_lines": stats["lines"],
        "accepted_invoices": stats["accepted_invoices"],
        "eligible_buyers": stats["eligible_buyers"],
        "sample_buyers": stats["sample_buyers"],
        "sample_orders": stats["sample_orders"],
        "sample_pence": sum(order["pence"] for order in replay["orders"]),
        "cohort_pairs": sum(map(len, replay["cohorts"].values())),
        "stats_checked": len(stats),
    }


def _rebuild_windows(source):
    histories, ranked, _, _, selected, stats, subminute = _select(source)
    if subminute:
        raise ValueError("Accepted invoice contains a subminute timestamp")
    rows = []
    for buyer in ranked:
        if buyer in selected:
            continue
        (new_time, new_amount), (old_time, old_amount) = histories[buyer][:2]
        minutes, remainder = divmod(new_time - old_time, timedelta(minutes=1))
        if remainder or minutes < 1 or min(old_amount, new_amount) < 1:
            raise ValueError("Invalid held-out sale window")
        rows.append([minutes, old_amount, new_amount])

    latest = [history[0][1] for history in histories.values()]
    # Explicit unordered enumeration provides a check independent of bin counts.
    diagnostics = {
        "accepted_invoices": stats["accepted_invoices"],
        "accepted_invoices_with_subminute_time": subminute,
        "eligible_buyers": len(latest),
        "eligible_pairs": len(latest) * (len(latest) - 1) // 2,
        "eligible_equal_latest_pairs": sum(a == b for a, b in combinations(latest, 2)),
        "eligible_equal_last_two": sum(h[0][1] == h[1][1] for h in histories.values()),
        "excluded_buyers": len(selected),
        "held_out_buyers": len(rows),
        "held_out_equal_last_two": sum(old == new for _, old, new in rows),
        "held_out_one_minute": sum(gap == 1 for gap, _, _ in rows),
        "by_ttl_minutes": {
            str(ttl): {
                "below": sum(gap < ttl for gap, _, _ in rows),
                "below_equal": sum(gap < ttl and old == new for gap, old, new in rows),
                "at_boundary": sum(gap == ttl for gap, _, _ in rows),
            }
            for ttl in (15, 60, 1440, 10080)
        },
    }
    return rows, diagnostics


def verify_windows(source: Path, windows: list) -> dict:
    """Verify every [gap in minutes, older pence, newer pence] in hash order."""
    rows, diagnostics = _rebuild_windows(source)
    _compare(rows, windows, "windows")
    return diagnostics
