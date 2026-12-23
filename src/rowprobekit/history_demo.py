"""Controlled, in-process expense lookups. Request contexts are synthetic fixtures."""

from __future__ import annotations

from collections import Counter
from typing import Any

from .record import denied, ok
from .spec import Obj, require

METHODS = ("shared", "projection", "late", "repeat", "untraced", "safe")
FEATURED = (
    ("north", "south"),
    ("north", "limited"),
    ("limited", "north"),
    ("north", "revoked"),
    ("north", "north", "south"),
    ("north", "north"),
)

# Data and business expectations are intentionally separate. Only the public
# exercise's captions may show these fixture values. General reports omit them.
_LEDGER = {
    ("north", "R17"): ("n17", "posted", 4200),
    ("south", "R17"): ("s17", "posted", 4200),
    ("north", "R23"): ("n23", "pending", 1280),
    ("south", "R23"): ("s23", "posted", 860),
}


def expense_plan() -> Obj:
    """The five context snapshots and six short examples used in the MCP exercise."""

    def request(tenant="north", view="finance", active=True, ref="R17"):
        return {"tenant": tenant, "view": view, "active": active, "ref": ref}

    return {
        "format": "rowprobekit/history-plan-v1",
        "name": "expenses",
        "steps": [
            {
                "id": "north",
                "request": request(),
                "expect": {"state": "posted", "total": 4200},
                "sources": ["n17"],
            },
            {
                "id": "south",
                "request": request(tenant="south"),
                "expect": {"state": "posted", "total": 4200},
                "sources": ["s17"],
            },
            {
                "id": "limited",
                "request": request(view="staff"),
                "expect": {"state": "posted"},
                "sources": ["n17"],
            },
            {"id": "revoked", "request": request(active=False), "deny": True},
            {
                "id": "other",
                "request": request(ref="R23"),
                "expect": {"state": "pending", "total": 1280},
                "sources": ["n23"],
            },
        ],
        "paths": [list(path) for path in FEATURED],
    }


def expense_factory(method="safe", *, observe=None):
    """Create an independent, process-local read cache for each test sequence.

    The optional observer is used only to illustrate these public examples.
    It records events at the actual access checks, cache lookups and reads.
    """
    require(method in (*METHODS, "control"), "Select a built-in expense method")

    def start():
        cache: dict[tuple[str, ...], tuple[str, Obj]] = {}
        popularity: Counter[tuple[str, ...]] = Counter()

        def emit(event, **details: Any):
            if observe is not None:
                observe({"event": event, **details})

        def request(context):
            tenant = context["tenant"]
            view = context["view"]
            ref = context["ref"]
            full = tenant, ref, view
            if method in ("shared", "repeat"):
                key = (ref, view)
            elif method == "projection":
                key = (tenant, ref)
            else:
                key = full

            def authorized():
                emit("check", active=context["active"])
                return context["active"]

            if method != "late" and not authorized():
                return denied()
            if method != "control" and key in cache:
                source, data = cache[key]
                emit("hit", source=source)
                return ok(dict(data), None if method == "untraced" else [source])
            if method != "control":
                emit("miss")
            if method == "late" and not authorized():
                return denied()
            source, state, amount = _LEDGER[tenant, ref]
            emit("read", source=source)
            result = {"state": state}
            if view == "finance":
                result["total"] = amount
            popularity[full] += 1
            if method != "control" and (method != "repeat" or popularity[full] >= 2):
                cache[key] = source, dict(result)
                emit("store", source=source)
            return ok(result, [source])

        return request

    return start
