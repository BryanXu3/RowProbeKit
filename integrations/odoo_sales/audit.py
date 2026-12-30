"""Recompute the full archive from the pinned CSV using Python's standard library alone."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DIGEST = "967c757230bac35acb92eaa2fc87c6d8c1aa115769e7408af930cfb2aea58f53"
PROTOCOL = "56f00e928e9ae34c41a8d9917285c1706a30705c167d1de74a9b1754ed294986"
METHODS = ("native", "sum", "swap", "mix", "unequal")
PAGES = [["Q01", "Q02", "Q03", "Q04"], ["Q05", "Q06", "Q07", "Q08"], ["Q09", "Q10", "Q11"], []]
PEER = {key: page[1 - i] for page in PAGES for i, key in enumerate(page[:2])}
CALLS = {
    "authenticate": 1,
    "sale.order.search_read": 28,
    "sale.order.line.search_read": 27,
    "sale.order.line.write": 24,
}


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


def read(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def same(actual, expected, where):
    # bool, int and float must remain distinct. All accepted leaves are JSON scalars.
    if type(actual) is not type(expected):
        raise ValueError(f"Unexpected type at {where}")
    if isinstance(expected, dict):
        if actual.keys() != expected.keys():
            raise ValueError(f"Unexpected fields at {where}")
        for key in expected:
            same(actual[key], expected[key], f"{where}.{key}")
    elif isinstance(expected, list):
        if len(actual) != len(expected):
            raise ValueError(f"Unexpected count at {where}")
        for i, item in enumerate(expected):
            same(actual[i], item, f"{where}[{i}]")
    elif actual != expected:
        raise ValueError(f"Unexpected value at {where}")


def fixture():
    for name, digest in (("ledger.csv", DIGEST), ("PROTOCOL.md", PROTOCOL)):
        same(hashlib.sha256((HERE / name).read_bytes()).hexdigest(), digest, name)
    rows = {}
    with (HERE / "ledger.csv").open(encoding="ascii", newline="") as stream:
        for key, owner, *numbers in list(csv.reader(stream))[1:]:
            if owner == "self":
                rows[key] = [
                    [int(q), int(u), int(q) * int(u)]
                    for q, u in zip(numbers[::2], numbers[1::2], strict=True)
                ]
    same(list(rows), [k for page in PAGES for k in page], "visible population")
    return rows


def used(label, method, position):
    # Independent algebra, without the consumer's mutable lists or observation code.
    page = next(p for p in PAGES if label in p)
    if method == "unequal" and label in (page[0], page[2]):
        return page[2 - page.index(label)]
    if method == "swap" or (method == "mix" and position == 3):
        return PEER.get(label, label)
    return label


def value(rows, label, method, edit=""):
    amount = 0
    for i in (1, 2, 3):
        parent = used(label, method, i)
        qty, unit, _ = rows[parent][i - 1]
        amount += qty * (unit + int(edit == f"{parent}-{i}"))
    return amount


def keys(label, method):
    if method == "native":
        return [label]
    return [f"{used(label, method, i)}-{i}" for i in (1, 2, 3)]


def snapshot(rows, page, direction, edit=""):
    labels = PAGES[page - 1]
    orders, lines, writers = [], [], {}
    for label in labels:
        orders.append(
            {"id": label, "cents": value(rows, label, "native", edit), "lines": keys(label, "sum")}
        )
        for method in METHODS:
            cents = value(rows, label, method, edit)
            receipt = {"kept": {"cents": cents, "sources": keys(label, method)}}
            if method != "native":
                receipt["scalar"] = {"cents": cents, "sources": None}
            writers.setdefault(method, {})[label] = receipt
    for label in sorted(labels, reverse=direction == "forward"):
        for slot in (3, 2, 1):
            key = f"{label}-{slot}"
            qty, unit, _ = rows[label][slot - 1]
            unit += int(edit == key)
            lines.append(
                {
                    "id": key,
                    "parent": label,
                    "slot": slot,
                    "qty": qty,
                    "unit": unit,
                    "subtotal": qty * unit,
                    "cents": qty * unit,
                }
            )
    return {"page": page, "orders": orders, "lines": lines, "writers": writers}


def expected_run(rows, direction):
    pages = [snapshot(rows, n, direction) for n in range(1, 5)]
    edits = []
    for n, page in enumerate(PAGES, 1):
        for key in page[:2]:
            for slot in (1, 3):
                alias = f"{key}-{slot}"
                edits.append(
                    {
                        "edit": alias,
                        "changed": snapshot(rows, n, direction, alias),
                        "restored": pages[n - 1],
                    }
                )
    if direction == "reverse":
        edits.reverse()
    return {"direction": direction, "calls": CALLS, "baseline": pages, "edits": edits}


def expected_result(rows):
    inventory = {
        key: {"expected": sum(line[2] for line in parts), "lines": parts, "peer": PEER.get(key)}
        for key, parts in rows.items()
    }
    cases = {}
    for method in METHODS:
        output = {}
        totals = {"amount_fail": 0, "edit_fail": {"1": 0, "3": 0}}
        modes = ("kept",) if method == "native" else ("kept", "scalar")
        for mode in modes:
            totals[mode] = {"pass": 0, "fail": 0, "review": 0}
        for label in rows:
            expected = inventory[label]["expected"]
            actual = value(rows, label, method)
            sources = keys(label, method)
            foreign = any(key.split("-")[0] != label for key in sources)
            cell = {"actual": actual, "sources": sources}
            totals["amount_fail"] += int(actual != expected)
            for mode in modes:
                if actual != expected or (mode == "kept" and foreign):
                    verdict = "fail"
                else:
                    verdict = "pass" if mode == "kept" else "review"
                cell[mode] = verdict
                totals[mode][verdict] += 1
            if label in PEER:
                cell["edits"] = {}
                for slot in ("1", "3"):
                    own = value(rows, label, method, f"{label}-{slot}")
                    peer = value(rows, label, method, f"{PEER[label]}-{slot}")
                    failed = (actual, own, peer) != (expected, expected + 1, expected)
                    cell["edits"][slot] = {
                        "own": own,
                        "peer": peer,
                        "verdict": "fail" if failed else "pass",
                    }
                    totals["edit_fail"][slot] += int(failed)
            output[label] = cell
        cases[method] = {"rows": output, "totals": totals}
    return {"format": "rowprobekit/odoo-sales-v1", "pages": PAGES, "inventory": inventory, "cases": cases}


def check_data(observations, result):
    rows = fixture()
    same(
        observations,
        {
            "format": "rowprobekit/odoo-observations-v1",
            "odoo": "18.0-20261229",
            "postgres": "17.12",
            "runs": [expected_run(rows, name) for name in ("forward", "reverse")],
        },
        "observations",
    )
    same(result, expected_result(rows), "results")


def checked(folder=HERE):
    observations = read(folder / "observations.json")
    result = read(folder / "results.json")
    check_data(observations, result)
    js = "const salesEvidence = " + json.dumps(result, ensure_ascii=True, separators=(",", ":")) + ";\n"
    same((folder / "evidence.js").read_text(encoding="utf-8"), js, "browser data")
    return result


def receipt(result, method, mode, label, slot):
    if method not in METHODS or mode not in ("kept", "scalar") or (method == "native" and mode != "kept"):
        raise ValueError("Invalid writer or evidence mode")
    if label not in result["inventory"] or slot not in ("1", "3"):
        raise ValueError("Invalid quotation or edit")
    cell = result["cases"][method]["rows"][label]
    row = result["inventory"][label]
    return {
        "format": "rowprobekit/odoo-cell-v1",
        "case": method,
        "mode": mode,
        "row": label,
        "slot": slot,
        "expected": row["expected"],
        "actual": cell["actual"],
        "sources": cell["sources"] if mode == "kept" else None,
        "verdict": cell[mode],
        "peer": row["peer"],
        "edit": cell.get("edits", {}).get(slot),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_mutually_exclusive_group(required=True)
    command.add_argument("--check", action="store_true")
    command.add_argument("--verify", type=Path, metavar="DOWNLOADED_JSON")
    command.add_argument("--case", nargs=4, metavar=("WRITER", "MODE", "LABEL", "SLOT"))
    args = parser.parse_args()
    try:
        result = checked()
        if args.check:
            print(
                "Verified two Sales passes, 56 pages, 24 edits with restores, five writers and browser evidence."
            )
            return 0
        if args.verify:
            saved = read(args.verify)
            item = receipt(result, *[saved[k] for k in ("case", "mode", "row", "slot")])
            same(saved, item, "export")
        else:
            item = receipt(result, *args.case)
        print(json.dumps(item, indent=2))
        return {"pass": 0, "fail": 1, "review": 3}[item["verdict"]]
    except (ValueError, OSError, TypeError, KeyError, RecursionError) as error:
        parser.error(f"Could not validate Sales evidence ({type(error).__name__})")


if __name__ == "__main__":
    raise SystemExit(main())
