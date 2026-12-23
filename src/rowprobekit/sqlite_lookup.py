"""Single-row checks for reviewed local SQLite lookups over synthetic records.

This Python API accepts a small SELECT shape. Never pass SQL from an untrusted
source. The input checks and SQLite limits do not provide a sandbox.
"""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing

from .engine import compare
from .record import capture, ok
from .spec import SPEC, Obj, bind_fixture, freeze, require, valid_id

_ID = r"[A-Za-z][A-Za-z0-9_]{0,47}"
_EQUAL = rf"({_ID})\s*=\s*:({_ID})"
_SELECT = re.compile(
    rf"SELECT\s+(?P<fields>{_ID}(?:\s*,\s*{_ID})*)\s+FROM\s+records\s+"
    rf"WHERE\s+(?P<tests>{_EQUAL}(?:\s+AND\s+{_EQUAL})*)"
    rf"(?:\s+ORDER\s+BY\s+(?P<sort>{_ID})(?:\s+(?P<direction>ASC|DESC))?)?"
    r"(?P<limit>\s+LIMIT\s+1)?\s*;?",
    re.IGNORECASE | re.ASCII,
)
_RESERVED = {"row_key", "rowid", "_rowid_", "oid"}


def _names(columns: tuple[str, ...]) -> str:
    # All names are checked against the validated schema before interpolation.
    return ", ".join(f'"{field}"' for field in columns)


def _statement(sql: str, fields: set[str], columns: tuple[str, ...]) -> tuple[str, set[str]]:
    """Rebuild from a closed grammar, keeping the evidence column out of caller control."""
    require(type(sql) is str and len(sql) <= 2048, "Expected a short SQLite lookup")
    match = _SELECT.fullmatch(sql.strip())
    require(
        match is not None,
        "Use SELECT columns FROM records WHERE field = :param with optional AND, ORDER BY and LIMIT 1",
    )
    require(
        tuple(s.strip() for s in match["fields"].split(",")) == columns,
        "Both SELECT lists must match the declared columns in order",
    )
    tests = re.findall(_EQUAL, match["tests"])
    allowed = fields | {"row_key"}
    require(len(tests) <= 16 and all(f in allowed for f, _ in tests), "Invalid or excessive filters")
    clause = " AND ".join(f'"{field}" = :{param}' for field, param in tests)
    query = f"SELECT rowid, {_names(columns)} FROM records WHERE {clause}"
    if order := match["sort"]:
        require(order in allowed | {"rowid"}, "Unknown order column")
        direction = (match["direction"] or "ASC").upper()
        query += f' ORDER BY "{order}" {direction}'
    if match["limit"]:
        query += " LIMIT 1"
    return query, {param for _, param in tests}


def _validate_rows(
    records: Obj, target: str, edits: Obj, columns: tuple[str, ...], params: Obj
) -> set[str]:
    require(valid_id(target) and target in records, "Expected a synthetic target identifier")
    require(
        set(records) == set(edits) and all(map(valid_id, records)), "Provide an edit for every record ID"
    )
    require(type(records[target]) is dict and 1 <= len(records[target]) <= 32, "Expected 1 to 32 fields")
    fields = set(records[target])
    lower = {key.lower() for key in fields}
    require(
        all(re.fullmatch(_ID, key) for key in fields)
        and len(lower) == len(fields)
        and not lower & _RESERVED,
        "Use distinct simple column names and leave SQLite row identifiers to the library",
    )
    require(
        all(type(key) is str and key in fields for key in columns) and len(set(columns)) == len(columns),
        "Expected distinct output columns from the fixture",
    )
    for key, row in records.items():
        edit = edits[key]
        require(type(row) is dict and set(row) == fields, "Every record needs the same columns")
        require(
            type(edit) is dict and bool(edit) and edit.keys() <= fields, "Edit existing fields in every row"
        )
        require(all(row[k] != v for k, v in edit.items()), "Every replacement must change its field")
    require(bool(set(columns) & edits[target].keys()), "The target edit must change the projected output")
    for data in (*records.values(), *edits.values(), params):
        require(
            all(v is None or type(v) in (str, int) for v in data.values()),
            "Use text, integers or None in records, edits and bindings",
        )
    return fields


def _read_only(action, table, _column, database, origin):
    if action == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ and table == "records" and database == "main" and origin is None:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def _observe(query: str, rows: Obj, columns: tuple[str, ...], params: Obj) -> Obj:
    # No affinity on business fields. Text "1" and integer 1 must stay distinct.
    fields = tuple(sorted(next(iter(rows.values()))))
    markers = ", ".join("?" for _ in range(len(fields) + 1))
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("PRAGMA temp_store = MEMORY")
        db.execute(f"CREATE TABLE records (row_key TEXT PRIMARY KEY, {_names(fields)})")
        keys = {}
        for key, row in rows.items():
            values = (key, *(row[field] for field in fields))
            inserted = db.execute(f"INSERT INTO records VALUES ({markers})", values)
            keys[inserted.lastrowid] = key
        db.execute("PRAGMA query_only = ON")
        db.set_authorizer(_read_only)
        db.set_progress_handler(lambda: 1, 20_000)
        selected = db.execute(query, params).fetchall()
    sources = [keys[result[0]] for result in selected]
    # A zero- or multi-row result has known sources but no single-row projection.
    data = dict(zip(columns, selected[0][1:], strict=True)) if len(selected) == 1 else {}
    return ok(data, sources)


def check_sqlite(
    reference: str,
    candidate: str,
    *,
    records: Obj,
    target: str,
    edits: Obj,
    columns: tuple[str, ...],
    params: Obj | None = None,
    rotate: bool = True,
    name: str = "lookup",
) -> Obj:
    """Check two reviewed SELECTs against one synthetic target, including selected-row evidence.

    Use SELECT col[, col] FROM records WHERE field = :param [AND ...]
    [ORDER BY field [ASC|DESC]] [LIMIT 1]. Match field spelling exactly.
    Each SELECT must project exactly the given columns. The library supplies
    row_key from the record IDs and binds :target. Supply all other named
    bindings in params. ORDER BY also accepts rowid for insertion order.

    Provide 2 to 31 flat records and one nonempty patch per ID in edits.
    Use text, safe integers or None. Each run patches just one row or none.
    Only editing the target may change its projection. Cyclic rotations are
    on by default. A lookup returning zero or multiple rows fails both the
    projection and selected-source checks. Only the final selection is
    observed. This API is for trusted code and cannot sandbox untrusted SQL.
    """
    require(type(rotate) is bool and valid_id(name), "Invalid SQLite lookup settings")
    require(type(records) is dict and 2 <= len(records) <= 31, "Expected 2 to 31 synthetic records")
    require(type(columns) is tuple and 1 <= len(columns) <= 32, "Provide a tuple of output column names")
    require(type(edits) is dict and len(edits) == len(records), "Provide an edit for every record ID")
    if params is None:
        params = {}
    require(type(params) is dict and len(params) <= 32, "Expected a dictionary of named bindings")
    seed = freeze([records, edits, params])
    require(len(seed) <= 64 * 1024, "SQLite fixture exceeds 64 KiB")
    records, edits, params = json.loads(seed)
    fields = _validate_rows(records, target, edits, columns, params)
    left, old_names = _statement(reference, fields, columns)
    right, new_names = _statement(candidate, fields, columns)
    require(
        set(params) == (old_names | new_names) - {"target"},
        "Bind exactly the named parameters except :target",
    )

    keys = list(records)
    others = {f"other-{i:02d}": key for i, key in enumerate(keys, 1) if key != target}
    shifts = {f"order-{i + 1:02d}": i for i in range(len(keys) if rotate else 1)}
    expected = {field: records[target][field] for field in columns}
    changed = {field: edits[target].get(field, value) for field, value in expected.items()}
    probes = [{"id": probe, "kind": "invariant"} for probe in others]
    probes.append({"id": "target", "kind": "responsive", "expect": changed})
    cases = [
        {
            "id": label,
            "tool": name,
            "args": {**params, "target": target},
            "expect": expected,
            "sources": [target],
            "probes": probes,
        }
        for label in shifts
    ]
    contract = bind_fixture(
        {"format": SPEC, "name": "sqlite-lookup", "cases": cases},
        {"plan": "sqlite-rotation-v1", "records": records, "edits": edits, "columns": list(columns)},
    )

    def run(build: str, query: str) -> Obj:
        def invoke(case, probe, _name, args):
            shift = shifts[case]
            rows = {key: records[key] for key in keys[shift:] + keys[:shift]}
            if probe != "base":
                key = target if probe == "target" else others[probe]
                rows[key] = {**rows[key], **edits[key]}
            return _observe(query, rows, columns, args)

        return capture(contract, build, invoke)

    return compare(contract, run("reference", left), run("candidate", right))
