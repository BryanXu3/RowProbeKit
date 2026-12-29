"""Trace a real Oscar order history page. Run in a fresh, single-threaded process."""

import argparse
import json
import sys
from collections import Counter
from contextlib import nullcontext
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
MODES = ("native", "exchange", "reorder", "detached", "input_only", "missing_event", "missing_receipt")
CONDITIONS = [(page, mode) for page in (1, 2) for mode in (MODES + ("different",) if page == 1 else MODES)]
BUYER = "sample"
OUTPUT = Path(__file__).with_name("results.json")


def check(value, message):
    if not value:
        raise ValueError(message)


def prepare():
    sys.path[:0] = [str(ROOT), str(ROOT / "src")]
    check(version("django-oscar") == "4.2.1" and version("django") == "5.2.20", "Use the pinned versions")
    from integrations.oscar_page import native

    check(Path(native.__file__).resolve().is_relative_to(ROOT), "Unexpected native store")
    return native


def open_fixture():
    native = prepare()
    ledger = [
        {"buyer": BUYER, "order": f"R{i:03}", "minute": 24 - i, "pence": 5700 if i == 3 else 4200}
        for i in range(1, 23)
    ]
    other = {"buyer": "second", "order": "S001", "minute": 25, "pence": 4200}
    store = native.open_store([other, *reversed(ledger)])
    check(store.page_size == 20, "Unexpected pagination")
    return store.client(BUYER), ledger


def table_of(response):
    from integrations.oscar_page.contents import OrderTable

    table = OrderTable()
    try:
        table.feed(response.content.decode(response.charset))
        table.close()
    except ValueError:
        return None
    return table if table.found and not table.inside else None


def visible_rows(ledger, number):
    expected = ledger[(number - 1) * 20 : number * 20]
    return [(row["order"], f"£{row['pence'] // 100:,}.{row['pence'] % 100:02}") for row in expected]


def assess(response, table, page_no, ledger, receipt, trace):
    from oscar.apps.customer.views import OrderHistoryView

    from integrations.oscar_page.amounts import observer

    expected = visible_rows(ledger, page_no)

    def uncertain(reason):
        return [("unknown", reason, None)] * len(expected)

    view = getattr(getattr(response, "resolver_match", None), "func", None)
    if (
        response.status_code != 200
        or getattr(view, "view_class", None) is not OrderHistoryView
        or getattr(response, "is_rendered", False) is not True
    ):
        return uncertain("view")
    if table is None:
        return uncertain("table")
    data = getattr(response, "context_data", None)
    if not data or any(name not in data for name in ("paginator", "page_obj", "orders")):
        return uncertain("context")
    paginator, page = data["paginator"], data["page_obj"]
    pages = (len(ledger) + 19) // 20
    links = [f"?page={n}" for n in (page_no - 1, page_no + 1) if 1 <= n <= pages]
    if (
        getattr(page, "number", None) != page_no
        or getattr(page, "object_list", None) is not data["orders"]
        or getattr(paginator, "per_page", None) != 20
        or vars(paginator).get("count") != len(ledger)
        or vars(paginator).get("num_pages") != pages
        or table.links != links
        or len(table.lines) != len(expected)
    ):
        return uncertain("pagination")
    rows = getattr(data["orders"], "_result_cache", None)
    if receipt is None or rows is None or receipt != tuple(vars(obj).get("number") for obj in rows):
        return uncertain("receipt")
    if receipt != tuple(label for label, _ in expected):
        return uncertain("page_scope")
    if not isinstance(trace, observer.Trace) or not trace.matches(rows, receipt):
        return uncertain("materialization")
    if any(
        type(i) is not int or not 0 <= i < len(rows) or field not in ("label", "amount")
        for i, field in trace.cells
    ):
        return uncertain("slot")
    decisions = []
    for slot, line in enumerate(table.lines, 1):
        status, reason, source = observer.decide(rows, receipt, slot, line, trace.cells)
        if status == "pass" and line[1] != expected[slot - 1][1]:
            status, reason = "fail", "amount"
        decisions.append((status, reason, source))
    return decisions


def request(client, ledger, page, mode, instrument, *, pair=(0, 1), source_map=None, assessor=assess):
    from django.db import connection
    from django.urls import reverse

    from integrations.oscar_page.amounts.controls import inject
    from integrations.oscar_page.amounts.observer import observe
    from integrations.oscar_page.native import _Reads

    reads = _Reads()
    with connection.execute_wrapper(reads):
        with observe() if instrument else nullcontext() as trace, inject(mode, pair, source_map=source_map):
            response = client.get(reverse("customer:order-list"), {"page": page})
        count = reads.selects
        table = table_of(response)
        decisions = None
        if instrument:
            if mode == "missing_event":
                trace.cells.pop((0, "amount"), None)
            receipt = None if mode == "missing_receipt" else tuple(reads.delivered)
            decisions = assessor(response, table, page, ledger, receipt, trace)
        check(count == reads.selects, "Verification executed SQL")
    return table, reads, decisions


def paired(
    clients, ledger, page, mode, *, pair=(0, 1), observed_first=False, source_map=None, assessor=assess
):
    visits = {}
    for active in (observed_first, not observed_first):
        visits[active] = request(
            clients[active], ledger, page, mode, active, pair=pair, source_map=source_map, assessor=assessor
        )
    before, baseline, _ = visits[False]
    after, reads, decisions = visits[True]
    check((before is None) == (after is None), "Observation changed table availability")
    if before is not None:
        check((before.lines, before.links) == (after.lines, after.links), "Observation changed content")
    check(baseline.delivered == reads.delivered, "Observation changed delivery")
    return after, baseline, reads, decisions


def condition(client, ledger, page, mode):
    after, baseline, reads, decisions = paired((client, client), ledger, page, mode)
    counts = Counter(status for status, _, _ in decisions)
    return {
        "page": page,
        "mode": mode,
        "rows": len(decisions),
        "visible_match": after is not None and visible_rows(ledger, page) == after.lines,
        "plain_selects": baseline.selects,
        "observed_selects": reads.selects,
        "order_selects": reads.order_selects,
        "line_selects": reads.line_selects,
        "verdict": next(s for s in ("fail", "unknown", "pass") if counts[s]),
        "counts": dict(counts),
        "issues": dict(Counter(r for s, r, _ in decisions if s != "pass")),
        "source_slots": [source for _, _, source in decisions],
    }


def measure(client, ledger):
    runs = [[condition(client, ledger, *pair) for pair in CONDITIONS] for _ in range(2)]
    check(runs[0] == runs[1], "Repeated observations differ")
    rows = runs[0]
    return {
        "format": "native-order-sources-v1",
        "django": version("django"),
        "django_oscar": version("django-oscar"),
        "passes": 2,
        "conditions": len(rows),
        "verdicts": dict(Counter(r["verdict"] for r in rows)),
        "rows": rows,
    }


def encode(data):
    head = json.dumps({k: v for k, v in data.items() if k != "rows"}, indent=2)
    lines = ",\n    ".join(map(json.dumps, data["rows"]))
    return head[:-2] + ',\n  "rows": [\n    ' + lines + "\n  ]\n}\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--case", nargs=2, metavar=("PAGE", "MODE"))
    action.add_argument("--json", action="store_true")
    action.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.case:
        page, mode = args.case
        if page not in ("1", "2") or (int(page), mode) not in CONDITIONS:
            parser.error("Select page 1 or 2 and a documented control")
    try:
        return execute(args)
    except Exception:  # noqa: BLE001 - fixture and template exceptions may include raw values
        print("Could not replay the synthetic study. Check dependencies and the snapshot.", file=sys.stderr)
        return 2


def execute(args):
    client, ledger = open_fixture()
    if args.case:
        page, mode = args.case
        result = condition(client, ledger, int(page), mode)
        print(json.dumps(result))
        return {"pass": 0, "fail": 1, "unknown": 3}[result["verdict"]]
    data = measure(client, ledger)
    if args.check and encode(data).encode() != OUTPUT.read_bytes():
        raise ValueError("Native observations differ from the snapshot")
    if args.json:
        print(encode(data), end="")
    else:
        print("Verified conditions", data["conditions"], data["verdicts"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
