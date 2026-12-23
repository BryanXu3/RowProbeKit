"""Check the per-line quantities for the fixed order sample against UCI 352, offline."""

import argparse
import json
import re
from collections import defaultdict
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from integrations.oscar_orders import extract
from integrations.oscar_orders.business import Sample, asset, ensure

FILE = Path(__file__).with_suffix(".json")
SHA256 = "6601b9f8a4d3ff11ffe25cf1da5a349e4486ec7f7fffe7360859555139e3b2a5"


def _counts(orders):
    return {
        "orders": len(orders),
        "lines": sum(map(len, orders.values())),
        "units": sum(map(sum, orders.values())),
    }


def _validate(data, sample):
    ensure(type(data) is dict and data.keys() == {"counts", "orders"}, "Unexpected quantity fields")
    orders = data["orders"]
    ensure(
        type(orders) is dict and orders.keys() == {row["order"] for row in sample.rows},
        "Wrong order aliases",
    )
    for quantities in orders.values():
        ensure(
            type(quantities) is list
            and quantities
            and all(type(n) is int and n > 0 for n in quantities)
            and quantities == sorted(quantities),
            "Expected sorted positive line quantities",
        )
    counts = _counts(orders)
    ensure(
        data["counts"] == counts and all(type(n) is int for n in data["counts"].values()),
        "Line or unit counts differ",
    )
    return orders


def units() -> dict[str, list[int]]:
    """Return fresh lists keyed by order alias. No workbook, openpyxl, Django or Oscar needed."""
    raw = FILE.read_bytes()
    ensure(sha256(raw).hexdigest() == SHA256, "Frozen line quantities changed")
    return _validate(json.loads(raw), Sample())


def _capture(lines, invoices):
    # Keep the exact same input for the original eligibility and cohort rules.
    for line in lines:
        number, count, stamp, price, buyer = line
        if re.fullmatch("[0-9]{6}", number):
            invoices[number].append(
                (
                    buyer,
                    extract._integer(stamp, 1440),
                    extract._integer(count, 1),
                    extract._integer(price, 100),
                )
            )
        yield line


def _assign(invoices, people, sample):
    histories = defaultdict(list)
    selected = set(people)
    for records in invoices.values():
        buyer, minute, _, _ = records[0]
        if buyer not in selected or not minute:
            continue
        # A bad line excludes its whole invoice, even when another invoice has the same timestamp.
        if any(b != buyer or t != minute or n <= 0 or p <= 0 for b, t, n, p in records):
            continue
        pence = sum(n * p for _, _, n, p in records)
        histories[buyer].append((minute, pence, sorted(n for _, _, n, _ in records)))

    orders = {}
    ensure(len(people) == len(sample.bills), "Buyer count differs")
    for index, buyer in enumerate(people, 1):
        history = sorted(histories[buyer], key=lambda item: item[0], reverse=True)
        ensure(len({t for t, _, _ in history}) == len(history), "Ambiguous invoice time")
        rows = sample.bills[f"b{index:04d}"]
        for position, (row, (_, pence, quantities)) in enumerate(zip(rows, history, strict=True)):
            ensure(row["minute"] == len(history) - position and row["pence"] == pence, "Invoice differs")
            orders[row["order"]] = quantities
    return orders


def _rebuild(source, sample):
    invoices = defaultdict(list)
    sales, stats = extract.aggregate(_capture(extract.line_items(source), invoices))
    ensure(extract.sample(sales, stats) == asset("sample.json"), "Source sample differs")
    ranked, selected, _ = extract.select(sales, stats)
    return _assign(invoices, [buyer for buyer in ranked if buyer in selected], sample)


def _replay(rows, targets):
    """Independently collect openpyxl rows by source invoice, retaining only selected dates."""
    parts = defaultdict(list)
    invalid = set()
    for number, _, _, quantity, stamp, price, customer, _ in rows:
        if not re.fullmatch("[0-9]{6}", str(number)):
            continue
        key = str(customer), stamp
        if key not in targets or type(quantity) is not int or quantity <= 0:
            invalid.add(number)
            continue
        exact = Decimal(str(price)) * 100
        penny = round(exact)
        if penny <= 0 or abs(exact - penny) > Decimal("0.000001"):
            invalid.add(number)
            continue
        parts[number].append((key, quantity, penny * quantity))

    result = {}
    for number, lines in parts.items():
        key = lines[0][0]
        if number in invalid or any(k != key for k, _, _ in lines):
            continue
        alias, total = targets[key]
        ensure(alias not in result, "More than one sale at the selected time")
        ensure(sum(value for _, _, value in lines) == total, "Independent invoice total differs")
        result[alias] = sorted(n for _, n, _ in lines)
    ensure(len(result) == len(targets), "Missing independent invoices")
    return result


def _independent(source, sample):
    from openpyxl import load_workbook

    from integrations.oscar_orders import verify_sample

    histories, ranked, _, _, selected, _, subminute = verify_sample._select(source)
    ensure(not subminute and len(selected) == len(sample.bills), "Independent selection differs")
    targets = {}
    # Rebuild even the order aliases from the independently ranked buyers and dates.
    for i, buyer in enumerate((b for b in ranked if b in selected), 1):
        history = histories[buyer]
        for offset, (date, amount) in enumerate(history):
            alias = f"o{len(targets) + 1:05d}"
            ensure(
                sample.rows[len(targets)]
                == {
                    "order": alias,
                    "buyer": f"b{i:04d}",
                    "minute": len(history) - offset,
                    "pence": amount,
                },
                "Independent invoice rank or amount differs",
            )
            targets[buyer, date] = alias, amount
    ensure(len(targets) == len(sample.rows), "Independent order count differs")
    book = load_workbook(extract._workbook(source), read_only=True, data_only=True)
    try:
        rows = book.worksheets[0].values
        ensure(next(rows) == verify_sample._COLUMNS, "Unexpected columns")
        return _replay(rows, targets)
    finally:
        book.close()


def check(source: Path) -> dict[str, int]:
    orders = units()
    sample = Sample()
    ensure(_rebuild(source, sample) == orders, "XML quantities differ")
    ensure(_independent(source, sample) == orders, "Independent quantities differ")
    return _counts(orders)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("zip", type=Path)
    parser.add_argument("--check", action="store_true", required=True)
    args = parser.parse_args()
    try:
        counts = check(args.zip)
    except ModuleNotFoundError:
        raise SystemExit("The independent check requires openpyxl") from None
    except Exception:  # noqa: BLE001 - workbook exceptions may contain original cell values.
        raise SystemExit("Could not verify the local UCI 352 ZIP, invoice sample or quantities") from None
    print(json.dumps(counts, sort_keys=True))


if __name__ == "__main__":
    main()
