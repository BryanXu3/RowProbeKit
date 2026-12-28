"""Independent, standard-library checks of both published summaries. No Django or replay imports."""

import argparse
import json
import sys
from collections import Counter, defaultdict
from hashlib import sha256
from math import comb
from pathlib import Path

HERE = Path(__file__).resolve().parent
SAMPLE = HERE.parents[1] / "oscar_orders" / "sample.json"
# integrations/oscar_orders/frozen.json, pinned independently of the reports.
DIGEST = "08e877d4ea1eaadb82bba377b3c95cff5eba760029b1603cab42d783d59d7f7a"
VERSIONS = {"django": "5.2.20", "django_oscar": "4.2.1", "passes": 2}


def _synthetic():
    # These faults change the first one or two cells, except for a missing whole-page receipt.
    faults = {
        "native": None,
        "exchange": "wrong_source",
        "reorder": "row_order",
        "detached": "unbound_object",
        "input_only": "filter_input",
        "missing_event": "event_count",
        "missing_receipt": "receipt",
        "different": "wrong_source",
    }
    rows = []
    for page, n in ((1, 20), (2, 2)):
        for mode, reason in faults.items():
            if mode == "different" and n < 3:
                continue
            sources = list(range(1, n + 1))
            if mode in ("exchange", "reorder"):
                sources[:2] = [2, 1]
            elif mode == "different":
                sources[0] = 3
            elif reason:
                missing = n if mode == "missing_receipt" else 1
                sources[:missing] = [None] * missing
            counts = Counter(
                "unknown" if src is None else "pass" if src == i else "fail"
                for i, src in enumerate(sources, 1)
            )
            verdict = next(s for s in ("fail", "unknown", "pass") if counts[s])
            rows.append(
                {
                    "page": page,
                    "mode": mode,
                    "rows": n,
                    "visible_match": mode not in ("reorder", "different"),
                    "plain_selects": 12 + n,
                    "observed_selects": 12 + n,
                    "order_selects": 2,
                    "line_selects": n,
                    "verdict": verdict,
                    "counts": dict(counts),
                    "issues": {reason: n - counts["pass"]} if reason else {},
                    "source_slots": sources,
                }
            )
    return {
        "format": "native-order-sources-v1",
        **VERSIONS,
        "conditions": len(rows),
        "verdicts": dict(Counter(row["verdict"] for row in rows)),
        "rows": rows,
    }


def _arm(name, sizes):
    pages, rows = len(sizes), sum(sizes)
    failures = 0 if name == "native" else pages
    swapped = 2 * failures
    # Each GET includes 10 ancillary SELECTs, COUNT and page, plus one line lookup per order.
    selects = 2 * (12 * pages + rows)
    peak = 12 + max(sizes) if pages else None
    return {
        "pages": pages,
        "expected_rows": rows,
        "missing_tables": 0,
        "empty_tables": 0,
        "pages_matching_ledger": 0 if name == "different_swap" else pages,
        "pages_matching_planned_display": pages,
        "page_verdicts": {"pass": pages - failures, "fail": failures, "unknown": 0},
        "row_verdicts": {"pass": rows - swapped, "fail": swapped, "unknown": 0},
        "bound_sources": rows,
        "confirmed_swapped_cells": swapped,
        "failure_reasons": {"wrong_source": swapped} if failures else {},
        "unknown_reasons": {},
        "sql": {
            "requests_each": 2 * pages,
            "plain_selects": selects,
            "observed_selects": selects,
            "max_plain_selects": peak,
            "max_observed_selects": peak,
            "pairs_with_delta": 0,
            "total_delta": 0,
            "max_delta": 0 if pages else None,
        },
    }


def _aggregate():
    try:
        raw = SAMPLE.read_bytes()
    except OSError:
        raise ValueError("Frozen invoice sample is unavailable") from None
    if sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Frozen invoice sample changed")
    grouped = defaultdict(list)
    for bill in json.loads(raw)["orders"]:
        grouped[bill["buyer"]].append((bill["minute"], bill["pence"]))
    sizes = {"native": [], "equal_swap": [], "different_swap": []}
    equal = total = 0
    for bills in grouped.values():
        bills.sort(reverse=True)
        for start in range(0, len(bills), 20):
            page = bills[start : start + 20]
            n = len(page)
            frequencies = Counter(price for _, price in page)
            # Group sizes determine every possible pair without replaying the selection loop.
            equal += sum(comb(count, 2) for count in frequencies.values())
            total += comb(n, 2)
            sizes["native"].append(n)
            if len(frequencies) < n:
                sizes["equal_swap"].append(n)
            if len(frequencies) > 1:
                sizes["different_swap"].append(n)
    pages = sizes["native"]
    return {
        "format": "oscar-page-sources-v1",
        **VERSIONS,
        "sample": {
            "buyers": len(grouped),
            "orders": sum(pages),
            "pages": len(pages),
            "empty_pages": pages.count(0),
            "single_row_pages": pages.count(1),
            "later_pages": len(pages) - len(grouped),
            "within_page_pairs": {"equal": equal, "different": total - equal},
        },
        "arms": {name: _arm(name, values) for name, values in sizes.items()},
    }


def _same(value, expected):
    if type(value) is not type(expected):
        return False
    if type(expected) is dict:
        return value.keys() == expected.keys() and all(_same(value[k], v) for k, v in expected.items())
    if type(expected) is list:
        return len(value) == len(expected) and all(
            _same(x, y) for x, y in zip(value, expected, strict=True)
        )
    return value == expected


def validate(synthetic, aggregate):
    """Accept decoded JSON objects. Raise ValueError on any schema, denominator or outcome mismatch."""
    if not _same(synthetic, _synthetic()):
        raise ValueError("Synthetic order evidence differs from the control design")
    if not _same(aggregate, _aggregate()):
        raise ValueError("Page evidence differs from the frozen ledger and control design")


def _unique(pairs):
    mapping = dict(pairs)
    if len(mapping) != len(pairs):
        raise ValueError("Repeated JSON member")
    return mapping


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--check", action="store_true", help="Check both local summaries (the default)")
    parser.parse_args()
    try:
        validate(
            *(
                json.loads((HERE / f).read_bytes(), object_pairs_hook=_unique)
                for f in ("results.json", "aggregate.json")
            )
        )
    except (OSError, ValueError, RecursionError):
        print("Could not verify the local order summaries.", file=sys.stderr)
        return 2
    print("Verified both order summaries against the control design and frozen ledger.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
