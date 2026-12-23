"""Observe the reservation callable at the Python SQLite fetch boundary."""
import sqlite3
from contextlib import closing

import policy
from rowprobekit import bind_fixture, capture, compare, denied, ok, unavailable


EDITS = {f"edit-{i}": key for i, key in enumerate(policy.EDITS, 1)}
DENIALS = {f"deny-{i}": req for i, req in enumerate(policy.DENIALS.values(), 1)}


def _contract():
    probes = [
        {"id": name, "kind": "responsive", "expect": policy.CHANGED}
        if key == policy.TARGET else {"id": name, "kind": "invariant"}
        for name, key in EDITS.items()
    ]
    probes.extend({"id": name, "kind": "deny", "expect_no_rows": True} for name in DENIALS)
    case = {
        "id": "reservation",
        "tool": "lookup",
        "args": policy.REQUEST,
        "expect": policy.EXPECTED,
        "sources": [policy.TARGET],
        "probes": probes,
    }
    return bind_fixture(
        {"format": "rowprobekit/v1", "name": "desk", "cases": [case]},
        [policy.TABLE, policy.KEY, policy.ROWS, policy.EDITS, policy.DENIALS],
    )


def _seed(db, edit):
    fields = tuple(next(iter(policy.ROWS.values())))
    columns = ", ".join(f'"{field}" TEXT NOT NULL' for field in fields)
    db.execute(f'CREATE TABLE "{policy.TABLE}" ("{policy.KEY}" TEXT PRIMARY KEY, {columns})')
    marks = ", ".join("?" for _ in range(1 + len(fields)))
    for key, row in policy.ROWS.items():
        if key == edit:
            row = row | policy.EDITS[key]
        db.execute(f'INSERT INTO "{policy.TABLE}" VALUES ({marks})', (key, *(row[f] for f in fields)))
    db.commit()
    db.execute("PRAGMA query_only = ON")


def _observe(function, probe, args):
    keys = set()
    incomplete = False

    def observe_row(cursor, row):
        nonlocal incomplete
        positions = [i for i, col in enumerate(cursor.description) if col[0] == policy.KEY]
        if len(positions) == 1 and row[positions[0]] in policy.ROWS:
            keys.add(row[positions[0]])
        else:
            incomplete = True
        return row

    with closing(sqlite3.connect(":memory:")) as db:
        _seed(db, EDITS.get(probe))
        db.row_factory = observe_row
        try:
            result = function(db, DENIALS.get(probe, args).copy())
        except policy.NoAccess:
            if probe not in DENIALS:
                return denied()
            return denied(sources=None if incomplete and not keys else sorted(keys))
        except TimeoutError:
            return unavailable()

    # Missing keys cannot erase proof that a different record was fetched.
    sources = None if incomplete and not (keys - {policy.TARGET}) else sorted(keys)
    return ok(result, sources=sources)


def evaluate(candidate) -> dict:
    contract = _contract()

    def run(build, function):
        def handle(_case, probe, _tool, args):
            return _observe(function, probe, args)

        return capture(contract, build, handle)

    return compare(contract, run("reference", policy.original), run("candidate", candidate))
