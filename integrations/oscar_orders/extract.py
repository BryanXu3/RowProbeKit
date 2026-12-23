"""Reduce the pinned UCI Online Retail workbook. No network or third-party readers."""

import argparse
import hashlib
import io
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from xml.etree import ElementTree as ET
from zipfile import ZipFile

ZIP_SHA256 = "f5385cbb54bbebf7196389109c6b0621faab0c304e3702548165e71c84aede8b"
BOOK_SHA256 = "43465a06f2ccf7c8b5bd2892bc7defb52f97487934fe93b16ae4c3936424676d"
FOLDER = Path(__file__).parent
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
ROW = NS + "row"
VALUE = NS + "v"
TOLERANCE = Decimal("0.000001")  # fraction of a penny (or a minute)
SALT = "oscar-order-v1/"


def _workbook(source):
    if source.stat().st_size != 23715478:
        raise ValueError("Provide the original UCI 352 ZIP")
    data = source.read_bytes()
    if hashlib.sha256(data).hexdigest() != ZIP_SHA256:
        raise ValueError("ZIP differs from the pinned UCI 352 download")
    with ZipFile(io.BytesIO(data)) as delivery:
        book = delivery.read("Online Retail.xlsx")
    if hashlib.sha256(book).hexdigest() != BOOK_SHA256:
        raise ValueError("Unexpected workbook content")
    return io.BytesIO(book)


def line_items(source):
    """Use only the verified single workbook's A, D, E, F and G columns."""
    with ZipFile(_workbook(source)) as xlsx, xlsx.open("xl/worksheets/sheet1.xml") as stream:
        strings = ["".join(item.itertext()) for item in ET.fromstring(xlsx.read("xl/sharedStrings.xml"))]
        rows = 0
        for _, node in ET.iterparse(stream, events=("end",)):
            if node.tag != ROW:
                continue
            row = {}
            for cell in node:
                key = cell.attrib["r"][0]
                if key in "ADEFG":
                    value = cell.findtext(VALUE)
                    if value is not None:
                        row[key] = strings[int(value)] if cell.get("t") == "s" else value
            node.clear()
            record = tuple(row.get(k, "") for k in "ADEFG")
            if not rows:
                if record != ("InvoiceNo", "Quantity", "InvoiceDate", "UnitPrice", "CustomerID"):
                    raise ValueError("Workbook layout changed")
            else:
                yield record
            rows += 1
        if rows != 541910:
            raise ValueError("Unexpected line count")


def _integer(text, multiplier):
    if not text:
        return 0
    decimal = Decimal(text) * multiplier
    nearest = round(decimal)
    return nearest if abs(decimal - nearest) <= TOLERANCE else 0


@dataclass
class Invoice:
    buyer: str
    minute: int
    pence: int = 0
    problems: set = field(default_factory=set)


def aggregate(lines, *, intervals=None):
    """If a row fails, discard its entire invoice. Report first reason in fixed order."""
    invoices = {}
    stats = Counter()
    for invoice, quantity, stamp, price, buyer in lines:
        stats["lines"] += 1
        stats["lines_without_buyer"] += int(not buyer)
        minute = _integer(stamp, 1440)
        item = invoices.get(invoice)
        if item is None:
            item = invoices[invoice] = Invoice(buyer, minute)
        if not re.fullmatch("[0-9]{6}", invoice):
            item.problems.add("non_sale")
        if not re.fullmatch("[0-9]{5}", buyer) or item.buyer != buyer:
            item.problems.add("buyer")
        if not minute or item.minute != minute:
            item.problems.add("time")
        units = _integer(quantity, 1)
        if units <= 0:
            item.problems.add("quantity")
        price_pence = _integer(price, 100)
        if price_pence <= 0:
            item.problems.add("price")
        item.pence += units * price_pence
    stats["invoices"] = len(invoices)
    groups = defaultdict(list)
    priority = ("non_sale", "buyer", "time", "quantity", "price")
    for item in invoices.values():
        if item.problems:
            stats["removed_" + min(item.problems, key=priority.index)] += 1
        else:
            groups[item.buyer].append((item.minute, item.pence))
            stats["accepted_invoices"] += 1
    stats["buyers_with_sale"] = len(groups)
    eligible = {}
    for name, sales in groups.items():
        if len(sales) < 2:
            stats["single_invoice"] += 1
        elif len({m for m, _ in sales}) < len(sales):
            stats["tied_time"] += 1
        else:
            recent = sorted(sales, reverse=True)
            eligible[name] = [total for _, total in recent]
            if intervals is not None:
                intervals[name] = recent[0][0] - recent[1][0]
    stats["eligible_buyers"] = len(eligible)
    stats["eligible_invoices"] = sum(len(x) for x in eligible.values())
    return eligible, stats


def select(sales, stats, pairs=64, limit=24):
    people = sorted(sales, key=lambda name: hashlib.sha256((SALT + name).encode()).digest())
    if len(people) < 2 * pairs:
        raise ValueError("Too few eligible customers")
    regular = list(zip(people[: 2 * pairs : 2], people[1 : 2 * pairs : 2], strict=True))
    amounts = defaultdict(list)
    for buyer in people[2 * pairs :]:
        amounts[sales[buyer][0]].append(buyer)
    pool = [group for group in amounts.values() if len(group) >= 2]
    stats["tied_latest_values_outside_regular"] = len(pool)
    stats["buyers_in_those_ties"] = sum(map(len, pool))
    matched = [(group[0], group[1]) for group in pool[:limit]]
    rotated = [(a, nxt[1]) for (a, _), nxt in zip(matched, matched[1:] + matched[:1], strict=True)]
    stages = {"regular": regular, "matched": matched, "rotated": rotated if len(matched) > 1 else []}
    selected = {person for group in regular + matched for person in group}
    return people, selected, stages


def sample(sales, stats, pairs=64, limit=24):
    people, selected, stages = select(sales, stats, pairs, limit)
    regular = stages["regular"]
    buyers = {}
    rows = []
    # The first two order keys were determined before any DB insert. No original IDs leave this function.
    for person in people:
        if person in selected:
            buyer = buyers[person] = f"b{len(buyers) + 1:04d}"
            for pos, total in enumerate(sales[person]):
                rows.append(
                    {
                        "buyer": buyer,
                        "order": f"o{len(rows) + 1:05d}",
                        "minute": len(sales[person]) - pos,
                        "pence": total,
                    }
                )
    cohorts = {key: [[buyers[a], buyers[b]] for a, b in group] for key, group in stages.items()}
    stats["sample_buyers"] = len(selected)
    stats["sample_orders"] = len(rows)
    stats["regular_equal"] = sum(sales[a][0] == sales[b][0] for a, b in regular)
    return {"source": ZIP_SHA256, "stats": dict(stats), "cohorts": cohorts, "orders": rows}


def build(source):
    return sample(*aggregate(line_items(source)))


def encoded(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path)
    output = parser.add_mutually_exclusive_group(required=True)
    output.add_argument("--check", action="store_true")
    output.add_argument("--write", type=Path, metavar="NEW_FILE")
    args = parser.parse_args()
    start = perf_counter()
    reduced = build(args.zip)
    text = encoded(reduced)
    if args.check:
        if text.encode() != (FOLDER / "sample.json").read_bytes():
            raise SystemExit("Local data differs from the checked-in sample")
    else:
        with args.write.open("x", encoding="utf-8", newline="\n") as out:
            out.write(text)
    print(reduced["stats"])
    print("Pairs", {k: len(v) for k, v in reduced["cohorts"].items()})
    print(f"Verified UCI sample · {perf_counter() - start:.3f} s")


if __name__ == "__main__":
    main()
