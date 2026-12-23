"""Two normal history visits per page plus a separate opt-in, next-page flow."""

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from integrations.oscar_orders.business import Sample, ensure
from rowprobekit import canonical, observed, ok
from rowprobekit.read_scope import check_read_scope

from .contents import verify_html

ROOT = Path(__file__).parent
PROTOCOL = "909a676dfed1e3b33e4e7df300f7a086d99abe625f80cf91ca2be2cd2b2a9666"
SIZE = 20
SQL = ("selects", "order_selects", "count_selects", "line_selects")
POLICIES = ("page", "next_optional", "next_required", "latest_only", "load_strict", "load_optional")


@dataclass(frozen=True, slots=True)
class Visit:
    buyer: str
    page: int
    pages: int
    bills: tuple[dict, ...]
    following: tuple[str, ...]

    @property
    def current(self):
        return tuple(x["order"] for x in self.bills)


def visits(sample, buyers=None):
    ensure(sha256((ROOT / "PROTOCOL.md").read_bytes()).hexdigest() == PROTOCOL, "Page study changed")
    result = []
    for buyer in sorted(sample.bills if buyers is None else buyers):
        records = sample.bills[buyer]
        pages = (len(records) + SIZE - 1) // SIZE
        for n in range(pages):
            bills = tuple(records[n * SIZE : (n + 1) * SIZE])
            following = records[(n + 1) * SIZE : (n + 2) * SIZE]
            result.append(Visit(buyer, n + 1, pages, bills, tuple(x["order"] for x in following)))
    return result


def open_store(sample):
    from .native import open_store as open_oscar

    shop = open_oscar(sorted(sample.rows, key=lambda x: x["minute"]))
    ensure(shop.page_size == SIZE, "Different Oscar page size")
    return shop


def accounts(store, plan):
    return [{key: store.client(key) for key in sorted({x.buyer for x in plan})} for _ in range(2)]


def get_pages(store, plan, sessions, trace=True):
    return [[store.page(clients[job.buyer], job.page, trace=trace) for job in plan] for clients in sessions]


def inspect_page(job, response, trace):
    size = verify_html(response, job.bills, job.page, job.pages)
    if trace:
        ensure(response.delivered == job.current, "Delivered order sequence differs")
        ensure(response.order_selects == 2 and response.count_selects == 1, "Order query profile changed")
        ensure(response.line_selects == size, "Line item query profile changed")
        ensure(
            response.selects >= response.order_selects + response.line_selects, "Inconsistent read count"
        )
    return size


def _checks(outcomes, name, rows, required, allowed=None):
    inputs = [observed(ok({}), list(records)) for records in rows]
    result = check_read_scope(
        inputs, required=list(required), allowed=list(allowed) if allowed is not None else None
    )
    outcomes[name][result["verdict"]] += 1


def _measure(responses):
    counts = Counter(dict.fromkeys(SQL, 0))
    for attempt in responses:
        for response in attempt:
            counts.update({k: getattr(response, k) for k in SQL})
            counts.update(requests=1, delivered=len(response.delivered))
    return dict(counts)


def inspect_pages(plan, responses, *, trace, outcomes=None):
    ensure(len(responses) == 2, "Two visits required")
    displayed = 0
    for job, first, second in zip(plan, *responses, strict=True):
        for page in (first, second):
            displayed += inspect_page(job, page, trace)
        if outcomes is None:
            continue
        ensure(trace, "Required observation missing")
        reads = first.delivered, second.delivered
        upper = job.current + job.following
        _checks(outcomes, "page", reads, job.current)
        if "next_optional" in outcomes:
            _checks(outcomes, "next_optional", reads, job.current, upper)
            _checks(outcomes, "next_required", reads, upper)
            if job.page == 1:
                _checks(outcomes, "latest_only", reads, job.current[:1])
    return displayed


def _load(store, plan, outcomes):
    """Our explicit two-GET wrapper. The Oscar view itself never adds these requests."""
    paged = [job for job in plan if job.pages > 1]
    ensure(paged and all(job.pages == 2 for job in paged), "Unexpected multi-page fixture")
    responses = get_pages(store, paged, accounts(store, paged))
    inspect_pages(paged, responses, trace=True)
    for i in range(0, len(paged), 2):
        first, second = paged[i : i + 2]
        ensure(first.buyer == second.buyer and first.following == second.current, "Changed page order")
        delivered = [row[i].delivered + row[i + 1].delivered for row in responses]
        _checks(outcomes, "load_strict", delivered, first.current)
        _checks(outcomes, "load_optional", delivered, first.current, first.current + second.current)
    return _measure(responses), _measure([row[1::2] for row in responses])


def counters(keys):
    return {k: Counter({"pass": 0, "fail": 0, "review": 0}) for k in keys}


def replay(sample, store, *, demo=False):
    buyers = (
        sorted(sample.bills)
        if not demo
        else [
            min(sample.bills, key=lambda b: (len(sample.bills[b]), b)),
            min(sample.bills, key=lambda b: (-len(sample.bills[b]), b)),
        ]
    )
    plan = visits(sample, buyers)
    outcomes = counters(POLICIES)
    responses = get_pages(store, plan, accounts(store, plan))
    displayed = inspect_pages(plan, responses, trace=True, outcomes=outcomes)
    native = _measure(responses)
    fetched, extra = _load(store, plan, outcomes)
    result = {
        "protocol": PROTOCOL,
        "size": SIZE,
        "customers": len(buyers),
        "multiple": sum(bool(x.following) for x in plan),
        "orders": displayed // 2,
        "pages": len(plan),
        "native": native,
        "prefetch": fetched,
        "second_page": extra,
        "policies": {key: dict(row) for key, row in outcomes.items()},
    }
    validate(result, plan)
    return result


def validate(result, plan=None):
    if plan is None:
        plan = visits(Sample())
    n = len(plan)
    buyers = sum(x.page == 1 for x in plan)
    records = sum(len(x.bills) for x in plan)
    multiple = sum(bool(x.following) for x in plan)
    only = sum(x.page == 1 and len(x.bills) == 1 for x in plan)
    quantities = [
        (n, 0),
        (n, 0),
        (n - multiple, multiple),
        (only, buyers - only),
        (0, multiple),
        (multiple, 0),
    ]
    expected = {
        "protocol": PROTOCOL,
        "size": SIZE,
        "customers": buyers,
        "multiple": multiple,
        "orders": records,
        "pages": n,
        "policies": {
            k: {"pass": yes, "fail": no, "review": 0}
            for k, (yes, no) in zip(POLICIES, quantities, strict=True)
        },
    }
    for key, subset in (
        ("native", plan),
        ("prefetch", [x for x in plan if x.pages > 1]),
        ("second_page", [x for x in plan if x.page == 2]),
    ):
        requests = len(subset) * 2
        rows = sum(len(x.bills) for x in subset) * 2
        expected[key] = {
            "requests": requests,
            "delivered": rows,
            "selects": requests * 12 + rows,
            "order_selects": 2 * requests,
            "count_selects": requests,
            "line_selects": rows,
        }
    ensure(canonical(expected) == canonical(result), "Storefront counts or decision totals changed")
    return result
