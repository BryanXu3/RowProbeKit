"""Portable predictions and cross-checks, independent of the database and observer."""

from __future__ import annotations

import json
from collections import Counter
from itertools import product

ISOLATION = {"rc": "READ COMMITTED", "rr": "REPEATABLE READ", "serial": "SERIALIZABLE"}
PRICES = {"equal": 4200, "different": 5700, "unchanged": None}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def settings_grid():
    return product(ISOLATION, PRICES, ("reuse", "clone", "fresh"), ("session", "call"))


def predict(level, change, query, boundary):
    current = 1 if change == "unchanged" else 2
    same_snapshot = boundary == "session" and level != "rc"
    visible = 1 if same_snapshot else current
    reuse = query == "reuse"
    actual = 1 if reuse else visible
    stale = current != actual
    return {
        "isolation": level,
        "case": change,
        "query": query,
        "transaction": boundary,
        "orders": [1, actual],
        "selects": [1, int(not reuse)],
        "same_object": reuse,
        "writer": current,
        "reader": visible,
        "released": current,
        "reply": "different" if stale and change == "different" else "match",
        "origin": "different" if stale else "match",
        "gate": "fail" if stale else "pass",
        "finding": "current" if not stale else "reader_behind" if visible != current else "reuse_possible",
    }


def equivalent(a, b):
    """Do not confuse boolean fields with 0 and 1."""
    return json.dumps(a, allow_nan=False, sort_keys=True) == json.dumps(b, allow_nan=False, sort_keys=True)


def verify(study, sqlite):
    require(set(study) == {"format", "server_version", "passes", "controls", "rows"}, "Unexpected metadata")
    require(type(study["server_version"]) is int and type(study["passes"]) is int, "Invalid version")
    require(study["format"] == "rowprobekit/postgres-visibility-v1", "Unexpected study")
    require(study["server_version"] // 10000 == 17 and study["passes"] == 2, "Wrong server or schedule")
    require(
        equivalent(
            study["controls"], [{"isolation": level, "first_read_after_commit": 2} for level in ISOLATION]
        ),
        "Changed first read controls",
    )
    require(
        equivalent(study["rows"], [predict(*k) for k in settings_grid()]), "Unexpected database observation"
    )
    require(sqlite["format"] == "rowprobekit/visibility-v1" and len(sqlite["rows"]) == 18, "SQLite input")
    fields = (
        "case",
        "query",
        "transaction",
        "orders",
        "selects",
        "same_object",
        "writer",
        "reader",
        "released",
        "reply",
        "origin",
        "gate",
    )
    expected = {tuple(r[k] for k in fields[:3]): r for r in sqlite["rows"]}
    require(len(expected) == 18, "Duplicated SQLite conditions")
    summary = []
    for level in ISOLATION:
        rows = [r for r in study["rows"] if r["isolation"] == level]
        findings = Counter(r["finding"] for r in rows)
        differing = []
        for r in rows:
            key = tuple(r[k] for k in fields[:3])
            other = expected[key]
            if any(r[k] != other[k] for k in fields):
                differing.append(key)
        # A read-committed control can differ even if both results are stale.
        # Reuse of an evaluated object can mask a difference in the reader probe.
        contrast = list(product(("equal", "different"), ("reuse", "clone", "fresh"), ("session",)))
        require(differing == (contrast if level == "rc" else []), "Unexpected cross-engine difference")
        summary.append(
            {
                "isolation": level,
                "observations": len(rows),
                "stale": sum(r["gate"] == "fail" for r in rows),
                "missed_by_amount": sum(r["gate"] == "fail" and r["reply"] == "match" for r in rows),
                "reader_behind": findings["reader_behind"],
                "reuse_possible": findings["reuse_possible"],
                "different_from_sqlite": len(differing),
            }
        )
    return summary
