"""Measure an unmodified Oscar order-history view and explicitly local controls."""

import argparse
import json
import sys
from collections import Counter
from contextlib import nullcontext
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from integrations.django_visibility import check_visibility
from integrations.oscar_visibility.store import (
    DJANGO,
    OSCAR,
    PRIOR,
    Reads,
    check,
    first_page,
    open_store,
    read_back,
)

CASES = {"equal": PRIOR, "different": 5700, "unchanged": None}
MODES = ("native", "held", "reuse", "reuse_count", "missing_origin")
SNAPSHOT = Path(__file__).with_name("results.json")
ROW_EVIDENCE = Path(__file__).with_name("row_evidence.json")


def run_case(shop, case, mode, *, with_rows=False):
    from django.db import transaction
    from oscar.apps.order.models import Order

    check(case in CASES and mode in MODES, "Unknown synthetic condition")
    amount = CASES[case]
    user, prior, later = shop.seed(amount)
    expected = (later.number, amount) if amount is not None else prior
    first, second, proof, probe, released = (Reads() for _ in range(5))
    reuse = mode in ("reuse", "reuse_count")
    with transaction.atomic() if mode == "held" else nullcontext():
        with first.watch(shop.reader):
            page = first_page(user)
            original = next(iter(page))
            previous = original.number, int(original.total_incl_tax * 100)
        check(previous == prior and first.delivered == [(user.pk, prior[0])], "Wrong initial delivery")

        with proof.watch(shop.writer):
            if amount is not None:
                shop.publish(later)
            committed = read_back(shop.writer, user)
        check(proof.commits == int(amount is not None), "Unexpected number of update commits")
        check(committed == expected, "Independent writer receipt differs from fixture")

        selected = None
        probes = 0

        def lookup():
            nonlocal selected
            with second.watch(shop.reader):
                if mode == "reuse_count":
                    # Local negative control. This reads a count without refreshing the evaluated page.
                    Order.objects.filter(user=user).count()
                orders = page if reuse else first_page(user)
                selected = next(iter(orders))
                source = None if mode == "missing_origin" else selected.number
                return source, int(selected.total_incl_tax * 100)

        def independent_read():
            nonlocal probes
            probes += 1
            with probe.watch(shop.reader):
                return read_back(shop.reader, user)

        diagnosis = check_visibility(
            shop.reader,
            previous=previous,
            expected=expected,
            committed=committed,
            lookup=lookup,
            probe=independent_read,
            corroborate=lambda: second.selects,
            fetched_keys=(lambda: second.order_keys(user.pk)) if with_rows else None,
        )
        check(selected is not None and diagnosis["verdict"] != "error", "Diagnostic execution failed")
        check(diagnosis["selects"] == second.selects, "Lookup count disagreement")
        check(probes == int(mode != "missing_origin"), "Unexpected number of reader probes")
        check(diagnosis["probe_selects"] == (probe.selects if probes else None), "Probe count disagreement")
        check(selected.user_id == user.pk, "Selected order outside customer scope")
        actual = selected.number, int(selected.total_incl_tax * 100)
        check(actual in (prior, expected), "Selected row outside the independent ledger")
        if reuse:
            check(selected is original and not second.delivered, "Unexpected page refresh")
        else:
            check(
                second.delivered and second.delivered[0] == (user.pk, selected.number),
                "Selected object does not match the first fetched order",
            )
            check(all(owner == user.pk for owner, _ in second.delivered), "Foreign order on page")

    with released.watch(shop.reader):
        final = read_back(shop.reader, user)
    check(final == expected, "Reader did not see the committed order after release")
    return {
        "case": case,
        "mode": mode,
        "updates": proof.commits,
        "first_selects": first.selects,
        "order_counts": [first.counts, second.counts],
        "page_rows": [len(first.delivered), len(second.delivered)],
        "writer_selects": proof.selects,
        "released_selects": released.selects,
        "returned": "prior" if actual == prior else "new",
        "released": "prior" if final == prior else "new",
        "same_object": selected is original,
        **diagnosis,
    }


def measure(shop, conditions=None, *, with_rows=False):
    conditions = list(product(CASES, MODES) if conditions is None else conditions)
    runs = [[run_case(shop, *condition, with_rows=with_rows) for condition in conditions] for _ in range(2)]
    check(runs[0] == runs[1], "Two independent runs disagreed")
    all_rows = runs[0] + runs[1]
    counts = {"sessions": len(all_rows)}
    for key in (
        "updates",
        "first_selects",
        "selects",
        "probe_selects",
        "writer_selects",
        "released_selects",
    ):
        counts[key] = sum(row[key] or 0 for row in all_rows)
    return {
        "format": "rowprobekit/oscar-visibility-v1",
        "django": DJANGO,
        "django_oscar": OSCAR,
        "passes": 2,
        "verdicts": dict(Counter(r["verdict"] for r in runs[0])),
        "counts": counts,
        "rows": runs[0],
    }


def compare_rows(original, observed):
    """Pair fresh runs and verify every measurement except the extra evidence and finding."""
    check(observed == {**original, "rows": observed["rows"]}, "Different costs or verdicts")
    rows = []
    for before, after in zip(original["rows"], observed["rows"], strict=True):
        delivered = after["fetched_rows"]
        check(delivered == before["page_rows"][1], "Incomplete delivery observer")
        check(
            after == {**before, "finding": after["finding"], "fetched_rows": delivered},
            "The two modes differ outside the row evidence and finding",
        )
        rows.append(
            {
                "case": before["case"],
                "mode": before["mode"],
                "selects": before["selects"],
                "fetched_rows": delivered,
                "verdict": before["verdict"],
                "without_rows": before["finding"],
                "with_rows": after["finding"],
            }
        )
    return {
        "format": "rowprobekit/oscar-row-evidence-v1",
        "django": DJANGO,
        "django_oscar": OSCAR,
        "passes_per_mode": original["passes"],
        "counts_per_mode": original["counts"],
        "changed": sum(row["without_rows"] != row["with_rows"] for row in rows),
        "rows": rows,
    }


def encode(study):
    head = json.dumps({k: v for k, v in study.items() if k != "rows"}, indent=2)
    rows = ",\n    ".join(json.dumps(r) for r in study["rows"])
    return head[:-2] + ',\n  "rows": [\n    ' + rows + "\n  ]\n}\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--json", action="store_true", help="print the complete regenerated study")
    mode.add_argument("--check", action="store_true", help="compare every stored byte")
    mode.add_argument("--case", nargs=2, metavar=("CHANGE", "MODE"), help="repeat a single condition")
    parser.add_argument("--with-rows", action="store_true", help="supply an independent order delivery log")
    args = parser.parse_args()
    if args.case and (args.case[0] not in CASES or args.case[1] not in MODES):
        parser.error("Choose equal|different|unchanged and native|held|reuse|reuse_count|missing_origin")
    with open_store() as shop:
        if args.with_rows and not args.case:
            original = measure(shop)
            study = compare_rows(original, measure(shop, with_rows=True))
            if args.check and encode(original).encode() != SNAPSHOT.read_bytes():
                raise SystemExit("Baseline Oscar visibility results differ from the snapshot")
        else:
            study = measure(shop, [args.case] if args.case else None, with_rows=args.with_rows)
    if args.case:
        print(json.dumps(study["rows"][0], indent=2))
    elif args.json:
        print(encode(study), end="")
    elif args.with_rows:
        if args.check and encode(study).encode() != ROW_EVIDENCE.read_bytes():
            raise SystemExit("Oscar row evidence differs from the paired snapshot")
        print("Findings changed", study["changed"], "of", len(study["rows"]), "with unchanged verdicts")
        print("Costs per evidence setting", study["counts_per_mode"])
    else:
        if args.check and encode(study).encode() != SNAPSHOT.read_bytes():
            raise SystemExit("Oscar visibility results differ from the snapshot")
        print("Two passes across", len(study["rows"]), "conditions", study["verdicts"])
        print("Total costs", study["counts"])
        if args.check:
            print("All measurements agree with the snapshot.")


if __name__ == "__main__":
    main()
