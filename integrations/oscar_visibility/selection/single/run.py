"""Gate one Oscar card, or compare a full replay to the two-session experiment."""

import argparse
import json
import sys
from collections import Counter
from copy import copy
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "src"))

from integrations.oscar_visibility.selection import card
from integrations.oscar_visibility.selection import run as paired
from integrations.oscar_visibility.store import (
    DJANGO,
    OSCAR,
    Reads,
    check,
    first_page,
    open_store,
    read_back,
)
from rowprobekit import check_visibility, selected_row

OUTPUT = Path(__file__).with_name("results.json")
EXIT = {"pass": 0, "fail": 1, "error": 2, "review": 3}


def one(shop, case, mode):
    """One isolated customer. No paired measurement or marker replay on this path."""
    price, template = paired.CASES[case], paired.MODES[mode]
    buyer, previous, later = shop.seed(price)
    first, writer, reads, probe = (Reads() for _ in range(4))
    with first.watch(shop.reader):
        prior = tuple(first_page(buyer))
        check((prior[0].number, int(card.pence(prior[0]))) == previous, "Wrong initial object")
    check(first.order_keys(buyer.pk) == (previous[0],), "Wrong initial receipt")
    with writer.watch(shop.writer):
        shop.publish(later)
        committed = read_back(shop.writer, buyer)
    check(writer.commits == 1, "Missing update commit")

    calls = 0
    events = []
    bindings, rendered, direct = (), None, False

    def amount(order):
        text = card.pence(order)
        events.append((order, int(text)))
        return text

    def lookup():
        nonlocal bindings, rendered, direct, calls
        calls += 1
        with reads.watch(shop.reader):
            page = prior if mode == "reuse" else tuple(first_page(buyer))
            bindings = tuple((obj, vars(obj).get("number")) for obj in page)
            context = {"orders": page}
            if mode == "substitute":
                context["substitute"] = copy(page[0])
            claim = page[1 if mode in ("honest_old", "wrong_claim") else 0].number
            body, direct = card.render(template, context, amount)
            rendered = int(body)
            return claim, rendered

    def selected():
        return selected_row(bindings, tuple(events), rendered=rendered, direct=direct)

    def independent_read():
        with probe.watch(shop.reader):
            return read_back(shop.reader, buyer)

    result = check_visibility(
        shop.reader,
        previous=previous,
        expected=(later.number, price),
        committed=committed,
        lookup=lookup,
        probe=independent_read,
        selected=selected,
        corroborate=lambda: reads.selects,
        fetched_keys=lambda: None if mode == "missing_rows" else reads.order_keys(buyer.pk),
    )
    check(calls <= 1 and probe.selects <= 1, "Repeated lookup or probe")
    costs = {
        "first": first.selects,
        "writer": writer.selects,
        "lookup": reads.selects,
        "probe": probe.selects,
        "marker": 0,
        "marker_renders": 0,
    }
    return {
        "case": case,
        "mode": mode,
        "lookups": calls,
        "page_rows": len(reads.delivered),
        **result,
    }, costs


def compare(shop, case, mode):
    # Finish the single check before constructing the two new baseline sessions.
    actual, current_cost = one(shop, case, mode)
    reference, a, b = paired.pair(shop, case, mode)
    check(actual["lookups"] == 1 and actual["verdict"] == reference["paired"], "Gate disagreement")
    for current, prior in (("declared", "declared"), ("selected", "observed")):
        old, new = reference[prior], actual[current]
        expected = (
            "selection_unknown"
            if current == "selected" and old["finding"] == "lookup_unknown"
            else old["finding"]
        )
        check((new["verdict"], new["finding"]) == (old["verdict"], expected), "Diagnosis disagreement")
    for field in ("reply", "page_rows", "fetched_rows"):
        check(actual[field] == reference[field], "Different lookup evidence")
    check(current_cost["lookup"] == a["lookup"] == b["lookup"], "Different lookup queries")
    check(current_cost["probe"] == max(a["probe"], b["probe"]), "Wrong probe count")
    row = {
        "case": case,
        "mode": mode,
        "paired": reference["paired"],
        "single": actual["verdict"],
        "finding": actual["finding"],
        "declared": actual["declared"]["finding"],
        "selected": actual["selected"]["finding"],
        "selects": current_cost["lookup"],
        "fetched_rows": actual["fetched_rows"],
        "probe_selects": current_cost["probe"],
        "paired_selects": a["lookup"] + b["lookup"],
        "paired_probes": a["probe"] + b["probe"],
    }
    return row, current_cost, a, b


def totals(sessions):
    counts = Counter()
    for session in sessions:
        counts.update(session)
    total = sum(counts[k] for k in ("first", "writer", "lookup", "probe", "marker"))
    return {"sessions": len(sessions), **counts, "total_selects": total}


def measure(shop):
    runs = [[compare(shop, *args) for args in product(paired.CASES, paired.MODES)] for _ in range(2)]
    check(runs[0] == runs[1], "Unstable measurements")
    rows = [r[0] for r in runs[0]]
    return {
        "format": "rowprobekit/oscar-single-v1",
        "django": DJANGO,
        "django_oscar": OSCAR,
        "passes": len(runs),
        "conditions": len(rows),
        "verdicts": dict(Counter(r["single"] for r in rows)),
        "costs": {
            "paired": totals([s for batch in runs for r in batch for s in r[2:]]),
            "single": totals([r[1] for batch in runs for r in batch]),
        },
        "rows": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--case", nargs=2, metavar=("CHANGE", "MODE"), help="one CI gate with a verdict exit code"
    )
    group.add_argument("--check", action="store_true", help="verify both live paths against the study")
    group.add_argument("--json", action="store_true", help="print the regenerated comparison")
    args = parser.parse_args()
    if args.case and (args.case[0] not in paired.CASES or args.case[1] not in paired.MODES):
        parser.error("Choose equal or different and a documented mode")
    try:
        with open_store() as shop:
            if args.case:
                result, _ = one(shop, *args.case)
                print(json.dumps(result))
                return EXIT[result["verdict"]]
            data = measure(shop)
        text = paired.encode(data)
        if args.check and text.encode() != OUTPUT.read_bytes():
            print("Measurements differ from the stored comparison", file=sys.stderr)
            return 1
        print(
            text
            if args.json
            else json.dumps({"verdicts": data["verdicts"], "costs": data["costs"]}) + "\n",
            end="",
        )
        return 0
    except Exception:  # noqa: BLE001 - keep driver errors and raw fixture details local.
        print(json.dumps({"verdict": "error", "finding": "fixture_error"}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
