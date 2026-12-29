"""Rebuild all expected API counts from invoice multiplicities. Standard library only."""

import argparse
import json
import sys
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
INVOICES = HERE.parent / "oscar_orders" / "sample.json"
OSCAR = HERE.parent / "oscar_page" / "amounts" / "aggregate.json"
DIGEST = "08e877d4ea1eaadb82bba377b3c95cff5eba760029b1603cab42d783d59d7f7a"


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Repeated JSON key")
    return obj


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def same(actual, expected):
    # JSON types are significant. In particular, true is not the integer 1.
    def dump(obj):
        return json.dumps(obj, sort_keys=True, allow_nan=False)

    if dump(actual) != dump(expected):
        raise ValueError("Unexpected API evidence")


def distribution(n, failures=0, reviews=0):
    return {"pass": n - failures - reviews, "fail": failures, "review": reviews}


def result(
    pages,
    *,
    detail=False,
    switched=False,
    different=False,
    loss=False,
    renderer=False,
    downstream=False,
    tagged=False,
    stripped=False,
    detached=False,
    extra=False,
):
    requests = len(pages)
    if detail:
        requests = 2 * len(pages) if switched or loss or detached or extra else sum(pages)
    cells = requests if detail else sum(pages)
    altered = 2 * len(pages) if switched else 0
    lost = requests if loss else 0
    surplus = requests if detail and (switched or extra) else 0
    selects = 2 * (requests + surplus if detail else 2 * requests)

    def check(failed=0, unknown=0, unresolved_changes=0):
        # Every eligible request receives the same intervention. A known failure has priority.
        return {
            "requests": distribution(
                requests, requests if failed else 0, requests if unknown and not failed else 0
            ),
            "cells": distribution(cells, failed, unknown),
            "rebound": distribution(altered, failed, unresolved_changes),
        }

    visible = altered if different else 0
    missed = lost if switched else 0
    source = check(
        0 if renderer or downstream else altered - missed, lost + int(detached) * requests, missed
    )
    combined = check(visible, cells - visible, altered - visible) if renderer else source
    if tagged:
        combined = check(0, altered, altered) if stripped else check(altered)
    return {
        "requests": requests,
        "cells": cells,
        "rebound": altered,
        "loaded_models": cells + surplus,
        "extra_models": surplus,
        "recorded_prices": cells - lost,
        "checks": {"json": check(visible), "field": source, "combined": combined},
        "sql": {
            "pairs": 2 * requests,
            "plain_selects": selects,
            "observed_selects": selects,
            "pairs_with_delta": 0,
        },
    }


def expected():
    raw = INVOICES.read_bytes()
    if sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Invoice file changed")
    buyers = defaultdict(list)
    for row in json.loads(raw)["orders"]:
        buyers[row["buyer"]].append((row["minute"], row["pence"]))
    sizes, equal, different = [], [], []
    for entries in buyers.values():
        by_rank = sorted(entries, reverse=True)
        for start in range(0, len(entries), 20):
            prices = Counter(value for _, value in by_rank[start : start + 20])
            total = sum(prices.values())
            sizes.append(total)
            if max(prices.values()) > 1:
                equal.append(total)
            if len(prices) > 1:
                different.append(total)
    lists = {
        "native": result(sizes),
        "equal_swap": result(equal, switched=True),
        "different_swap": result(different, switched=True, different=True),
        "missing_event": result(equal, loss=True),
        "partial_swap": result(equal, switched=True, loss=True),
        "renderer_equal": result(equal, switched=True, renderer=True),
        "renderer_different": result(different, switched=True, different=True, renderer=True),
        "after_render": result(equal, switched=True, downstream=True),
        "tag_identity": result(equal, downstream=True, tagged=True),
        "tagged_swap": result(equal, switched=True, downstream=True, tagged=True),
        "tag_loss": result(equal, switched=True, downstream=True, tagged=True, stripped=True),
    }
    details = {
        # One native GET per invoice. Use the two directions only for paired controls.
        "native": result(sizes, detail=True),
        "equal_swap": result(equal, detail=True, switched=True),
        "different_swap": result(different, detail=True, switched=True, different=True),
        "missing_event": result(equal, detail=True, loss=True),
        "detached": result(equal, detail=True, detached=True),
        "extra_read": result(equal, detail=True, extra=True),
    }
    return {
        "format": "order-api-sources-v1",
        "django": "5.2.20",
        "drf": "3.18.3",
        "passes": 2,
        "buyers": len(buyers),
        "orders": sum(sizes),
        "endpoints": {"list": lists, "detail": details},
    }


def compare_oscar(results, oscar):
    for name in ("native", "equal_swap", "different_swap"):
        drf = results["endpoints"]["list"][name]
        page = oscar["arms"][name]
        for level, source in (("cells", "row_verdicts"), ("requests", "page_verdicts")):
            counts = drf["checks"]["combined"][level]
            same(
                page[source], {"pass": counts["pass"], "fail": counts["fail"], "unknown": counts["review"]}
            )
        same(
            [
                page["pages"],
                page["expected_rows"],
                page["pages_matching_ledger"],
                page["bound_sources"],
                page["confirmed_swapped_cells"],
            ],
            [
                drf["requests"],
                drf["cells"],
                drf["checks"]["json"]["requests"]["pass"],
                drf["recorded_prices"],
                drf["checks"]["combined"]["rebound"]["fail"],
            ],
        )


def validate_timing(cost, results):
    def code(name):
        lines = (HERE / name).read_text(encoding="utf-8").splitlines()
        return len([s for s in lines if s.strip() and not s.strip().startswith("#")])

    def timing(record, requests):
        samples = record["samples_ns"]
        if not (
            type(samples) is list
            and len(samples) == 6
            and all(
                type(pair) is list
                and len(pair) == 2
                and all(type(n) is int and 0 < n < 10**12 for n in pair)
                for pair in samples
            )
        ):
            raise ValueError("Malformed timing pairs")
        baseline, observed = zip(*samples, strict=True)
        return {
            "requests_per_batch": requests,
            "samples_ns": samples,
            "median_plain_ns": round(median(baseline)),
            "median_observed_ns": round(median(observed)),
            "median_paired_delta_ns": round(median(b - a for a, b in samples)),
        }

    same(
        cost,
        {
            "format": "order-api-cost-v1",
            "observer_nonblank_noncomment": code("observer.py"),
            "terminal_nonblank_noncomment": code("terminal.py"),
            "python": "3.12.14",
            "order": ["plain", "observed"] * 3,
            "endpoints": {
                name: timing(cost["endpoints"][name], arms["native"]["requests"])
                for name, arms in results["endpoints"].items()
            },
            "rewrite": timing(
                cost["rewrite"], 20 * results["endpoints"]["list"]["after_render"]["requests"]
            ),
        },
    )


def validate(results, cost, oscar):
    try:
        same(results, expected())
        compare_oscar(results, oscar)
        validate_timing(cost, results)
    except (KeyError, IndexError, TypeError, OverflowError):
        raise ValueError("Malformed API evidence") from None


def checked():
    results = read(HERE / "results.json")
    cost = read(HERE / "cost.json")
    validate(results, cost, read(OSCAR))
    return {"results": results, "cost": cost}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--check", action="store_true", help="Verify the archived counts and timing arithmetic"
    )
    parser.parse_args()
    try:
        checked()
    except (OSError, ValueError, RecursionError):
        print("Could not verify the API comparison.", file=sys.stderr)
        return 2
    print("Verified API controls, overlapping Oscar counts and paired timing arithmetic.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
