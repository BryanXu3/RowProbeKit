"""Read an immutable invoice history at a test clock. Only the application owns the cache."""

import hashlib
import json
from datetime import timedelta
from pathlib import Path

from rowprobekit import HistoryTrial, ok

from ..oscar_orders.business import ensure
from ..oscar_orders.shop import EPOCH, open_shop

ROOT = Path(__file__).parent
POLICIES = {
    "direct": None,
    "unlimited": None,
    "minutes15": 15,
    "hour": 60,
    "day": 1440,
    "week": 10080,
    "refresh": 10080,
}
PATHS = {"invoices": ["prior", "new"], "edge": ["near", "new"], "unchanged": ["new", "new"]}


def windows():
    data = json.loads((ROOT / "windows.json").read_bytes())
    sha = hashlib.sha256((ROOT / "PROTOCOL.md").read_bytes()).hexdigest()
    ensure(data["protocol"] == sha, "The time protocol changed")
    result = data["windows"]
    ensure(len(result) == 2581, "Expected 2,581 held-out accounts")
    for item in result:
        ensure(len(item) == 3 and all(type(v) is int and v > 0 for v in item), "Invalid invoice window")
    return result


def rows(position, window):
    elapsed, old, new = window
    buyer = f"h{position:04d}"
    return [
        {"buyer": buyer, "order": buyer + "-prev", "minute": 0, "pence": old},
        {"buyer": buyer, "order": buyer + "-last", "minute": elapsed, "pence": new},
    ]


def make_trial(position, window):
    prior, current = rows(position, window)
    gap = current["minute"]

    def step(alias, minute, bill):
        return {
            "id": alias,
            # These are controls of the test harness. The business tool accepts no timestamp.
            "request": {"buyer": bill["buyer"], "at": minute, "phase": alias},
            "expect": {"pence": bill["pence"]},
            "sources": [bill["order"]],
        }

    return HistoryTrial(
        {
            "format": "rowprobekit/history-plan-v1",
            "name": "invoice-clock",
            "steps": [step("prior", 0, prior), step("near", gap - 1, prior), step("new", gap, current)],
            "paths": list(PATHS.values()),
        }
    )


class Timeline:
    """A temporary Oscar DB. Retain the user boundary from OrderHistoryView."""

    def __init__(self, entries):
        data = [row for n, entry in enumerate(entries, 1) for row in rows(n, entry)]
        self.shop = open_shop(data)
        self.cutoffs = {row["buyer"]: row["minute"] for row in data}

    @property
    def selects(self):
        return self.shop.selects

    def latest(self, buyer, minute):
        from django.db import connection
        from django.test import RequestFactory
        from oscar.apps.customer.views import OrderHistoryView

        request = RequestFactory().get("/accounts/orders/")
        request.user = self.shop._users[buyer]
        view = OrderHistoryView()
        view.setup(request)
        view.form = view.form_class()
        with connection.execute_wrapper(self.shop._count):
            visible = view.get_queryset().filter(date_placed__lte=EPOCH + timedelta(minutes=minute))
            order, total = visible.order_by("-date_placed").values_list("number", "total_incl_tax")[0]
        return order, int(total * 100)


def build_handler(policy, timeline, *, notice=None):
    """A new cache per path. Time is measured in minutes, with no wall-clock sleeps."""
    from cachetools import LRUCache, TTLCache

    now = 0
    previous = {}
    ttl = POLICIES[policy]
    delay = 0 if policy == "refresh" else notice
    ensure(delay is None or (type(delay) is int and delay >= 0), "Expected a non-negative delivery delay")
    cache = LRUCache(maxsize=8) if ttl is None else TTLCache(maxsize=8, ttl=ttl, timer=lambda: now)

    def latest(buyer):
        # The experiment supplies a reliable order-change event on the transition.
        if delay is not None:
            arrival = timeline.cutoffs[buyer] + delay
            if previous.get(buyer, now) < arrival <= now:
                cache.pop(buyer, None)
        previous[buyer] = now
        if policy == "direct":
            return timeline.latest(buyer, now)
        key = buyer  # The same customer and operation, but the data behind them can change.
        try:
            return cache[key]
        except KeyError:
            row = timeline.latest(buyer, now)
            cache[key] = row
            return row

    def advance(request):
        nonlocal now
        ensure(request["at"] >= now, "The clock cannot go backwards")
        now = request["at"]
        source, amount = latest(request["buyer"])
        return ok({"pence": amount}, sources=[source])

    return advance
