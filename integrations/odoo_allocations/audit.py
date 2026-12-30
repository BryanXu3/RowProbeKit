"""Rebuild the synthetic quotation and export decisions from the frozen CSV, offline."""

import argparse
import csv
import hashlib
import json
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
DIGESTS = {
    "ledger.csv": "cf2439c800099bb277b5ed501c08aac42ce66ce867ae4bd87378ab233510f391",
    "PROTOCOL.md": "a651e5ec7f81cb0b2d9ca23caa1102fba4bdd5654cf6e3c1f15666f0af679604",
}
CASES = ("split", "merge", "swap", "missing", "round", "late")
PRICES = ("1250", "1251", "1252")
CENTERS = ("North", "South")


def unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return data


def read(path):
    with path.open("rb") as stream:
        data = stream.read(1024 * 1024 + 1)
    if len(data) > 1024 * 1024:
        raise ValueError("Unexpected file size")
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique)


def same(actual, expected, where):
    # Every approved leaf is a JSON integer, string or null. Keep True, 1 and 1.0 distinct.
    if json.dumps(actual, sort_keys=True, allow_nan=False) != json.dumps(
        expected, sort_keys=True, allow_nan=False
    ):
        raise ValueError(f"Unexpected {where}")


def ledger():
    for name, digest in DIGESTS.items():
        same(hashlib.sha256((HERE / name).read_bytes()).hexdigest(), digest, name)
    with (HERE / "ledger.csv").open(encoding="ascii", newline="") as stream:
        return {key: tuple(map(int, numbers)) for key, *numbers in list(csv.reader(stream))[1:]}


def percent(cents, rate):
    return int((Decimal(cents) * rate / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def quotation(rows, delta, reverse=False):
    lines = []
    for source, (quantity, unit, discount, tax, _) in rows.items():
        if source == "A":
            unit += delta
        net = percent(quantity * unit, 100 - discount)
        lines.append(
            {
                "source": source,
                "quantity": quantity,
                "unit": unit,
                "discount": discount,
                "net": net,
                "total": net + percent(net, tax),
            }
        )
    net = sum(row["net"] for row in lines)
    total = sum(row["total"] for row in lines)
    return {
        "quote": "R01",
        "net": net,
        "tax": total - net,
        "total": total,
        "lines": lines[::-1] if reverse else lines,
    }


def native(rows, direction):
    # The detail query sorts by descending ID. Forward insertion returns C, B, A.
    forward = direction == "forward"
    baseline = quotation(rows, 0, forward)
    return {
        "direction": direction,
        "calls": {
            "authenticate": 1,
            "sale.order.search_read": 5,
            "sale.order.line.search_read": 5,
            "sale.order.line.write": 4,
        },
        "baseline": baseline,
        "edits": [
            {"delta": delta, "changed": quotation(rows, delta, forward), "restored": baseline}
            for delta in ((1, 2) if forward else (2, 1))
        ],
    }


def matrix(rows, quote, case):
    cells = []
    for row in quote["lines"]:
        source, total = row["source"], row["total"]
        rate = rows[source][-1]
        if case in ("swap", "missing", "late"):
            rate = 100 - rate  # A and B are complements. C is 50%.
        north = percent(total, rate)
        south = percent(total, 100 - rate) if case == "round" else total - north
        for target, amount in zip(CENTERS, (north, south), strict=True):
            cells.append({"source": source, "target": target, "amount": amount})
    return cells


def decision(rows, quote, case):
    # This is a fixed prediction table for the registered controls. It does
    # not import the client or implement the library's general decision logic.
    swapped = case in ("swap", "late")
    missing = case == "missing"
    rounding = case == "round"
    wrong_centers = rounding or ((swapped or missing) and quote["lines"][0]["unit"] == 1252)
    codes = []
    if swapped or rounding:
        codes.append("ALLOCATION_MISMATCH")
    if wrong_centers:
        codes.append("TARGET_TOTAL")
    if missing:
        codes.append("UNKNOWN_SOURCE")
    verdict = "fail" if swapped or wrong_centers else "review" if missing else "pass"
    pairs = ["different" if swapped else "unknown" if missing else "match"] * 4
    pairs.extend(["match", "different" if rounding else "match"])
    values = matrix(rows, quote, case)
    bundles = [[c] for c in reversed(values)] if case == "split" else [values[::2], values[1::2]]
    outputs = []
    for group in bundles:
        outputs.append(
            {
                "target": group[0]["target"],
                "amount": sum(c["amount"] for c in group),
                "parts": [
                    {
                        "source": None if missing and c["source"] != "C" else c["source"],
                        "amount": c["amount"],
                    }
                    for c in group
                ],
            }
        )
    result = {
        "outputs": outputs,
        "checks": {
            "centers": "fail" if wrong_centers else "pass",
            "membership": "review" if missing else "pass",
            "sources": "review" if missing else "fail" if rounding else "pass",
        },
        "report": {
            "format": "rowprobekit/allocations-v1",
            "verdict": verdict,
            "codes": codes,
            "pairs": pairs,
            "unexpected": [],
            "unbalanced": [],
            "untraced": [0, 1] if missing else [],
        },
    }
    if case == "late":
        result["before"] = decision(rows, quote, "merge")
    return result


def check_data(observations, result):
    rows = ledger()
    same(
        observations,
        {
            "format": "rowprobekit/odoo-allocation-reads-v1",
            "odoo": "18.0-20261229",
            "postgres": "17.12",
            "runs": [native(rows, direction) for direction in ("forward", "reverse")],
        },
        "Sales reads and restorations",
    )
    prices = {}
    for delta, price in enumerate(PRICES):
        quote = quotation(rows, delta)
        prices[price] = {
            "quote": quote,
            "expected": matrix(rows, quote, "merge"),
            "cases": {name: decision(rows, quote, name) for name in CASES},
        }
    same(result, {"format": "rowprobekit/odoo-allocations-v1", "prices": prices}, "allocation checks")


def checked(folder=HERE):
    result = read(folder / "results.json")
    check_data(read(folder / "observations.json"), result)
    script = "const allocationEvidence = " + json.dumps(result, separators=(",", ":")) + ";\n"
    same((folder / "evidence.js").read_text(encoding="utf-8"), script, "browser evidence")
    return result


def receipt(data, case, price):
    if case not in CASES or price not in PRICES:
        raise ValueError("Unexpected case or price")
    state = data["prices"][price]
    return {
        "format": "rowprobekit/allocation-example-v1",
        "case": case,
        "price": price,
        "quote": state["quote"],
        "expected": state["expected"],
        **state["cases"][case],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_mutually_exclusive_group(required=True)
    command.add_argument("--check", action="store_true")
    command.add_argument("--case", nargs=2, metavar=("WRITER", "A_UNIT_CENTS"))
    command.add_argument("--verify", type=Path, metavar="DOWNLOADED_JSON")
    args = parser.parse_args()
    try:
        data = checked()
        if args.check:
            print(
                "Verified two Sales passes, ten quotation snapshots, six writers at three prices and browser data."
            )
            return 0
        if args.verify:
            saved = read(args.verify)
            item = receipt(data, saved["case"], saved["price"])
            same(saved, item, "export")
        else:
            item = receipt(data, *args.case)
        print(json.dumps(item, indent=2))
        return {"pass": 0, "fail": 1, "review": 3}[item["report"]["verdict"]]
    except (ValueError, OSError, TypeError, KeyError, RecursionError) as error:
        parser.error(f"Invalid allocation evidence ({type(error).__name__})")


if __name__ == "__main__":
    raise SystemExit(main())
