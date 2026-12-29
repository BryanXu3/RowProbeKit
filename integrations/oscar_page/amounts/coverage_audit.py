"""Independent bit-mask oracle for the frozen pairs. Standard library only, no replay code."""

import argparse
import json
import sys
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from integrations.oscar_page.amounts.verify import DIGEST, SAMPLE, VERSIONS, _same, _unique

OUTPUT = Path(__file__).with_name("coverage.json")


def census():
    raw = SAMPLE.read_bytes()
    if sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Frozen sample changed")
    accounts = defaultdict(list)
    for bill in json.loads(raw)["orders"]:
        accounts[bill["buyer"]].append((bill["minute"], bill["pence"]))
    pages = []
    for bills in accounts.values():
        bills.sort(reverse=True)
        for start in range(0, len(bills), 20):
            page = bills[start : start + 20]
            sizes = Counter(value for _, value in page).values()
            if max(sizes) > 2:
                raise ValueError("Pair-only oracle needs a new design")
            pages.append((len(page), sum(k == 2 for k in sizes)))
    return pages


def oracle(pages, reuse):
    # Give every repeated destination a distinct bit. In a pair, changing either
    # destination determines its only possible alternate source.
    width = 0
    rows = 0
    combinations = 1
    plans = {
        key: Counter(rows=0, detected=0, located_cells=0, loss_trials=0, loss_unknown=0, robust=0)
        for key in ("first", "group", "all")
    }
    global_faults = []
    for size, pairs in pages:
        if not pairs:
            continue
        full = (1 << (2 * pairs)) - 1
        half = full // 3  # binary 0101...01
        masks = [m for m in range(1, full + 1) if reuse or m & half == (m >> 1) & half]
        rows += size * len(masks)
        combinations *= 1 + len(masks)
        global_faults.extend(m << width for m in masks)
        width += 2 * pairs
        for name, watch in (("first", 1), ("group", half), ("all", full)):
            hits = [(watch & m).bit_count() for m in masks]
            plans[name].update(
                rows=watch.bit_count(),
                detected=len(masks) - hits.count(0),
                located_cells=sum(hits),
                loss_trials=len(masks) * watch.bit_count(),
                loss_unknown=hits.count(0) * watch.bit_count() + hits.count(1),
                robust=len(masks) - hits.count(0) - hits.count(1),
            )
    if width != 14:
        raise ValueError("Unexpected frozen destination count")
    best, robust = [0] * (width + 1), [0] * (width + 1)
    for watch in range(1 << width):
        n = watch.bit_count()
        overlap = [(watch & fault).bit_count() for fault in global_faults]
        detected = len(overlap) - overlap.count(0)
        best[n] = max(best[n], detected)
        robust[n] = max(robust[n], detected - overlap.count(1))
    sizes = Counter(str(f.bit_count()) for f in global_faults)
    return {
        "variants": len(global_faults),
        "whole_ledger_combinations": combinations - 1,
        "rows_rendered": rows,
        "wrong_cells": sum(f.bit_count() for f in global_faults),
        "by_wrong_cells": dict(sizes),
        "plans": {key: dict(row) for key, row in plans.items()},
        "best": best,
        "best_after_loss": robust,
    }


def expected():
    pages = census()
    n = sum(size for size, _ in pages)
    models = {"permutation": oracle(pages, False), "reuse": oracle(pages, True)}
    total = len(pages) + models["reuse"]["variants"]
    rows = n + models["reuse"]["rows_rendered"]
    erasures = sum(2 * pairs * 4**pairs for _, pairs in pages)
    selects = 2 * (12 * total + rows)
    return {
        "format": "oscar-source-coverage-v1",
        **VERSIONS,
        "ledger": {
            "pages": len(pages),
            "orders": n,
            "pages_by_repeated_groups": dict(Counter(str(k) for _, k in pages)),
            "largest_group": 2,
        },
        "replay": {
            "tables_matching_ledger": total,
            "bound_cells": rows,
            "single_event_erasures": erasures,
            "unknown_cells_after_erasures": erasures,
            "requests_each": 2 * total,
            "plain_selects": selects,
            "observed_selects": selects,
            "pairs_with_delta": 0,
        },
        "models": models,
    }


def validate(report):
    if not _same(report, expected()):
        raise ValueError("Source coverage does not match the independent finite oracle")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--check", action="store_true", help="Verify the local snapshot (default)")
    parser.parse_args()
    try:
        validate(json.loads(OUTPUT.read_bytes(), object_pairs_hook=_unique))
    except (OSError, ValueError, RecursionError):
        print("Could not verify the source coverage snapshot.", file=sys.stderr)
        return 2
    print("Verified all budgets against 16,384 monitoring sets per model.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
