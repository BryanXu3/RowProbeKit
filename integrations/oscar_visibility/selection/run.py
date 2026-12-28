"""Compare declared and independently selected order sources on disposable Oscar pages."""

import argparse
import json
import sys
from collections import Counter
from copy import copy
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from integrations.django_visibility import check_visibility
from integrations.oscar_visibility.selection import card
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

CASES = {"equal": PRIOR, "different": 5700}
MODES = {
    "normal": card.FIRST,
    "honest_old": card.OLDER,
    "wrong_display": card.OLDER,
    "wrong_claim": card.FIRST,
    "missing_rows": card.FIRST,
    "reuse": card.FIRST,
    "substitute": card.SUBSTITUTE,
    "hidden": card.HIDDEN,
    "broken": card.BROKEN,
}
OUTPUT = Path(__file__).with_name("results.json")


def mark_display(source, context, earlier):
    """Post-test oracle. Replace both formatters with identity markers and replay the same card."""
    page = context["orders"]

    def marker(order):
        if order is earlier:
            return "reused"
        if order is page[0]:
            return "latest"
        if len(page) == 2 and order is page[1]:
            return "older"
        return "detached"

    body, _ = card.render(source, context, marker, marker)
    check(body in ("reused", "latest", "older", "detached"), "Unknown oracle output")
    return body


def session(shop, case, mode, *, observe):
    """Run a new buyer, commit, lookup and probe. The application has no fixture expectation."""
    price, source = CASES[case], MODES[mode]
    buyer, previous, later = shop.seed(price)
    first, proof, second, probe, replay = (Reads() for _ in range(5))
    with first.watch(shop.reader):
        primed = tuple(first_page(buyer))
        check((primed[0].number, int(card.pence(primed[0]))) == previous, "Initial object mismatch")
    check(first.order_keys(buyer.pk) == (previous[0],) and len(primed) == 1, "Unexpected initial page")
    with proof.watch(shop.writer):
        shop.publish(later)
        committed = read_back(shop.writer, buyer)
    expected = later.number, price
    check(proof.commits == 1 and committed == expected, "Unconfirmed fixture update")

    context = {}
    witness = card.Selection()
    binding = claim = rendered = None
    interrupted = False

    def lookup():
        nonlocal binding, claim, interrupted, rendered
        with second.watch(shop.reader):
            page = primed if mode == "reuse" else tuple(first_page(buyer))
            context["orders"] = page
            if mode == "substitute":
                context["substitute"] = copy(page[0])
            claim = page[1 if mode in ("honest_old", "wrong_claim") else 0].number
            try:
                body, direct = card.render(source, context, witness.amount if observe else card.pence)
            except card.RenderingFailure:
                interrupted = True
                raise
            if observe:
                key, binding = witness.resolve(page, body, direct)
            else:
                key = claim
            rendered = int(body)
            return key, rendered

    def independent_read():
        with probe.watch(shop.reader):
            return read_back(shop.reader, buyer)

    result = check_visibility(
        shop.reader,
        previous=previous,
        committed=committed,
        expected=expected,
        lookup=lookup,
        probe=independent_read,
        corroborate=lambda: second.selects,
        fetched_keys=lambda: None if mode == "missing_rows" else second.order_keys(buyer.pk),
    )
    # The oracle runs only after the checker has returned. It supplies no evidence to the gate.
    check(interrupted == (mode == "broken"), "Unexpected render failure")
    check((result["verdict"] == "error") == interrupted, "Unexpected diagnostic error")
    expected_page = () if mode == "reuse" else (expected[0], previous[0])
    check(tuple(second.delivered) == tuple((buyer.pk, key) for key in expected_page), "Unexpected delivery")
    page = context["orders"]
    if mode != "reuse":
        check(tuple(vars(row).get("number") for row in page) == expected_page, "Unexpected order sequence")
    if interrupted:
        displayed = "error"
    else:
        check(result["selects"] == second.selects, "Unexpected lookup cost")
        with replay.watch(shop.reader):
            displayed = mark_display(source, context, primed[0])
        check(not replay.selects, "Marker replay issued SQL")
        total = previous[1] if displayed in ("older", "reused") else price
        check(rendered == total, "Rendered amount disagrees with the independent marker")
    check((result["probe_selects"] or 0) == probe.selects, "Unexpected probe cost")
    check(claim in (previous[0], expected[0]), "Unknown declaration")
    common = {
        "claim": "latest" if claim == expected[0] else "older",
        "displayed": displayed,
        "reply": result["reply"],
        "selects": second.selects,
        "page_rows": len(second.delivered),
        "fetched_rows": result["fetched_rows"],
    }
    outcome = {key: result[key] for key in ("verdict", "finding", "probe_selects")}
    costs = {
        "first": first.selects,
        "writer": proof.selects,
        "lookup": second.selects,
        "probe": probe.selects,
        "marker": replay.selects,
        "marker_renders": int(not interrupted),
    }
    return common, outcome, binding, costs


def pair(shop, case, mode):
    before, declared, _, a = session(shop, case, mode, observe=False)
    after, observed, binding, b = session(shop, case, mode, observe=True)
    check(before == after, "Observing the formatter changed a page, reply or lookup cost")
    verdicts = {declared["verdict"], observed["verdict"]}
    paired = next(status for status in ("error", "fail", "review", "pass") if status in verdicts)
    row = {
        "case": case,
        "mode": mode,
        **before,
        "binding": binding,
        "declared": declared,
        "observed": observed,
        "paired": paired,
    }
    return row, a, b


def indexing_control(shop):
    """A lazy index, a second traversal after output and deliberate preloading."""
    buyer, _, later = shop.seed(PRIOR)
    shop.publish(later)
    rows = []
    for policy in ("index", "rescan", "preload"):
        trace, witness = Reads(), card.Selection()
        with trace.watch(shop.reader):
            orders = first_page(buyer)
            if policy == "preload":
                orders = tuple(orders)
            body, direct = card.render(card.FIRST, {"orders": orders}, witness.amount)
            if policy == "rescan":
                orders = tuple(orders)
            check(direct and int(body) == PRIOR and len(witness.events) == 1, "Unexpected indexed output")
            selected = witness.events[0][0]
            equal = selected == orders[0] if policy != "index" else None
            identical = selected is orders[0] if policy != "index" else None
        rows.append(
            {
                "strategy": policy,
                "selects": trace.selects,
                "page_rows": len(trace.delivered),
                "equal": equal,
                "identical": identical,
            }
        )
    return rows


def measure(shop):
    records = []
    for _ in range(2):
        rows = []
        per_pass = {"declared": Counter(), "observed": Counter()}
        for case, mode in product(CASES, MODES):
            row, a, b = pair(shop, case, mode)
            rows.append(row)
            per_pass["declared"].update(a)
            per_pass["observed"].update(b)
        records.append((rows, indexing_control(shop), per_pass))
    check(records[0] == records[1], "Repeated selections disagree")
    costs = {
        side: {key: sum(record[2][side][key] for record in records) for key in counts}
        for side, counts in per_pass.items()
    }
    stale = [r for r in rows if r["displayed"] in ("older", "reused")]
    return {
        "format": "rowprobekit/oscar-selection-v1",
        "django": DJANGO,
        "django_oscar": OSCAR,
        "passes": 2,
        "conditions": len(rows),
        "stale": len(stale),
        "stale_passed": {
            "declared": sum(r["declared"]["verdict"] == "pass" for r in stale),
            "observed": sum(r["observed"]["verdict"] == "pass" for r in stale),
            "paired": sum(r["paired"] == "pass" for r in stale),
        },
        "paired_verdicts": dict(Counter(r["paired"] for r in rows)),
        "from_pass": dict(Counter(r["paired"] for r in rows if r["declared"]["verdict"] == "pass")),
        "costs": costs,
        "indexing_control": records[0][1],
        "rows": rows,
    }


def encode(data):
    head = json.dumps({k: v for k, v in data.items() if k != "rows"}, indent=2)
    rows = ",\n    ".join(map(json.dumps, data["rows"]))
    return head[:-2] + ',\n  "rows": [\n    ' + rows + "\n  ]\n}\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true", help="rerun and compare all recorded bytes")
    action.add_argument("--json", action="store_true", help="print the paired study")
    action.add_argument("--case", nargs=2, metavar=("CHANGE", "MODE"), help="run one matched pair")
    args = parser.parse_args()
    if args.case and (args.case[0] not in CASES or args.case[1] not in MODES):
        parser.error("Choose equal or different and a documented mode")
    with open_store() as shop:
        if args.case:
            print(json.dumps(pair(shop, *args.case)[0], indent=2))
            return
        data = measure(shop)
    if args.json:
        print(encode(data), end="")
        return
    if args.check and encode(data).encode() != OUTPUT.read_bytes():
        raise SystemExit("Selection observations differ from the snapshot")
    print("Confirmed stale displays", data["stale"], "across", data["conditions"], "controls")
    print("Stale displays passed", data["stale_passed"])
    print("Paired verdicts", data["paired_verdicts"])
    print("Previously passing cases", data["from_pass"])
    print("Counts across both passes", data["costs"])


if __name__ == "__main__":
    main()
