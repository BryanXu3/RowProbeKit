"""Observe an existing, trusted Python lookup over an isolated SQLite fixture.

The boundary is a result row fetched into Python. This adapter does not
measure query plans, physical scans, other connections or untrusted code.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Awaitable, Callable
from contextlib import closing, contextmanager

from .engine import compare
from .fetches import observed
from .record import capture, capture_async, denied, ok, unavailable
from .spec import MAX_FETCHES, SPEC, InputError, Obj, bind_fixture, canonical, freeze, require, valid_id

Handler = Callable[[sqlite3.Connection, Obj], Obj]
AsyncHandler = Callable[[sqlite3.Connection, Obj], Awaitable[Obj]]
_IDENTIFIER = re.compile(r"[a-zA-Z][a-zA-Z0-9_]{0,47}")
_SPECIAL = {"rowid", "_rowid_", "oid"}
_FUNCTIONS = {
    "abs",
    "coalesce",
    "count",
    "ifnull",
    "length",
    "lower",
    "ltrim",
    "max",
    "min",
    "nullif",
    "round",
    "rtrim",
    "substr",
    "substring",
    "sum",
    "total",
    "trim",
    "typeof",
    "upper",
}


class LookupRefused(Exception):
    """Use a dedicated application exception to distinguish a denial from a fault."""


class LookupUnavailable(Exception):
    """A transport or validation failure without a dependable business response."""


class _Observation:
    def __init__(self, key: str, records: Obj, style: str):
        self.key = key.lower()
        self.known = set(records)
        self.named = style == "row"
        self.rows: list[str | None] = []
        self.complete = True
        self.overflow = False

    def __call__(self, cursor, row):
        if len(self.rows) >= MAX_FETCHES:
            self.overflow = True
            raise InputError("Observation limit reached")
        indices = [
            i for i, col in enumerate(cursor.description) if col[0].isascii() and col[0].lower() == self.key
        ]
        # A custom text_factory may fold distinct primary keys into the same
        # string. Count the delivery, but never certify that transformed ID.
        plain = cursor.connection.text_factory is str
        alias = row[indices[0]] if len(indices) == 1 and plain else None
        self.rows.append(alias if type(alias) is str and alias in self.known else None)
        return sqlite3.Row(cursor, row) if self.named else row


class _Cursor(sqlite3.Cursor):
    def __setattr__(self, name, value):
        if name == "row_factory":
            observer = self.connection.observer
            if observer is not None and value is not observer:
                observer.complete = False
        super().__setattr__(name, value)


class _Connection(sqlite3.Connection):
    """Keep an accidental row-factory replacement from certifying an empty read."""

    observer: _Observation | None = None

    def __setattr__(self, name, value):
        if name == "row_factory" and self.observer is not None and value is not self.observer:
            self.observer.complete = False
        super().__setattr__(name, value)

    def cursor(self, factory=_Cursor):
        if factory is sqlite3.Cursor:
            factory = _Cursor
        if factory is not _Cursor and self.observer is not None:
            self.observer.complete = False
        return super().cursor(factory)

    def execute(self, sql, parameters=(), /):
        return self.cursor().execute(sql, parameters)


def _identifier(name: str) -> bool:
    return type(name) is str and _IDENTIFIER.fullmatch(name) is not None


def _declaration(records: Obj, edits: Obj, table: str, key: str) -> tuple[str, str, list[str]]:
    require(
        _identifier(table) and not table.lower().startswith("sqlite_"), "Use a simple SQLite table alias"
    )
    require(_identifier(key) and key.lower() not in _SPECIAL, "Use a simple, explicit key column")
    require(type(records) is dict and 2 <= len(records) <= 31, "Use 2–31 synthetic records")
    require(type(edits) is dict and set(edits) == set(records), "Provide one edit for each record")
    first = next(iter(records.values()))
    require(type(first) is dict and 1 <= len(first) <= 32, "Use 1–32 data columns")
    fields = list(first)
    names = [key, *fields]
    require(
        all(_identifier(n) and n.lower() not in _SPECIAL for n in fields)
        and len({n.lower() for n in names}) == len(names),
        "Use distinct, simple SQLite column aliases",
    )
    for alias, row in records.items():
        require(
            valid_id(alias) and type(row) is dict and row.keys() == first.keys(),
            "Inconsistent synthetic records",
        )
        edit = edits[alias]
        require(
            type(edit) is dict and edit and edit.keys() <= row.keys(), "Edit existing columns in each row"
        )
        require(
            all(canonical(row[k]) != canonical(v) for k, v in edit.items()),
            "Each edit must change its value",
        )
    declaration = [f'"{key}" TEXT PRIMARY KEY NOT NULL']
    for field in fields:
        values = [data[field] for source in (records, edits) for data in source.values() if field in data]
        kinds = {type(value) for value in values if value is not None}
        require(
            len(kinds) <= 1 and kinds <= {str, int, bool},
            "Use one non-null scalar type per SQLite column (text, integer or boolean)",
        )
        affinity = "TEXT" if str in kinds else "INTEGER" if kinds else "BLOB"
        declaration.append(f'"{field}" {affinity}' + (" NOT NULL" if None not in values else ""))
    create = f'CREATE TABLE "{table}" ({", ".join(declaration)})'
    insert = f'INSERT INTO "{table}" VALUES ({", ".join("?" for _ in names)})'
    return create, insert, fields


@contextmanager
def _connection(fixture: Obj, schema, records: Obj):
    table = fixture["table"]
    create, insert, fields = schema
    log = _Observation(fixture["key"], records, fixture["row_style"])

    def authorize(action, arg1, arg2, database, _origin):
        if action == sqlite3.SQLITE_SELECT:
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ and arg1 == table:
            # COUNT(*) may report an empty column without a database name.
            if database == "main" or (database is None and arg2 == ""):
                return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_FUNCTION and arg2 in _FUNCTIONS:
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    with closing(sqlite3.connect(":memory:", factory=_Connection)) as db:
        db.execute("PRAGMA temp_store = MEMORY")
        db.execute(create)
        db.executemany(insert, ((k, *(row[f] for f in fields)) for k, row in records.items()))
        db.commit()
        db.execute("PRAGMA query_only = ON")
        db.set_authorizer(authorize)
        db.set_progress_handler(lambda: 1, 100_000)
        db.row_factory = log
        db.observer = log
        yield db, log


def _record(result: Obj, log: _Observation) -> Obj:
    require(not log.overflow, "Observation limit reached")
    return observed(result, log.rows, complete=log.complete)


class SQLiteTrial:
    """Bind one existing handler(db, request) to a small, isolated test suite.

    No handler sees the expected answer, selected IDs, scenario or version name.
    Records are inserted in mapping order with a separate text primary key.
    Return the key in each business SELECT so the observer can identify rows.
    Set row_style='row' for sqlite3.Row. Boolean cells are integers in SQLite.
    Use rotation only if the correct answer is independent of insertion order.
    Set presence=True only when removing unrelated records one at a time
    and keeping just the target must not affect a successful lookup.
    """

    def __init__(
        self,
        *,
        records: Obj,
        target: str,
        request: Obj,
        edits: Obj,
        expected: Obj,
        changed: Obj,
        denials: Obj | None = None,
        refused: type[Exception] = LookupRefused,
        table: str = "records",
        key: str = "row_key",
        name: str = "lookup",
        rotate: bool = False,
        presence: bool = False,
        row_style: str = "tuple",
    ):
        require(type(presence) is bool, "The presence option must be boolean")
        require(valid_id(name) and valid_id(target), "Use public case and target aliases")
        require(
            type(rotate) is bool and row_style in ("tuple", "row"),
            "Choose tuple or row and boolean rotation",
        )
        require(
            isinstance(refused, type)
            and issubclass(refused, Exception)
            and refused.__module__ != "builtins"
            and not issubclass(refused, (OSError, sqlite3.Error, InputError, LookupUnavailable)),
            "Use a dedicated business exception for refusals",
        )
        require(type(request) is dict, "Provide a request object")
        negatives = {} if denials is None else denials
        require(type(negatives) is dict, "Supply a mapping of refusal names to complete requests")
        fixture = {
            "adapter": "sqlite-handler-v1",
            "records": records,
            "target": target,
            "request": request,
            "edits": edits,
            "denials": negatives,
            "table": table,
            "key": key,
            "row_style": row_style,
            "rotate": rotate,
            "refused": [refused.__module__, refused.__qualname__],
        }
        if presence:
            fixture["presence"] = "leave-out-and-alone-v1"
        self._data = freeze(fixture)
        require(len(self._data) <= 65536, "Keep the synthetic SQLite fixture within 64 KiB")
        self._schema = _declaration(records, edits, table, key)
        require(target in records, "Target missing from the fixture")
        self._refused = refused
        self._edits = {f"other-{i:02d}": key for i, key in enumerate(records, 1) if key != target}
        probes = [{"id": other, "kind": "invariant"} for other in self._edits]
        self._edits["target"] = target
        probes.append({"id": "target", "kind": "responsive", "expect": changed})
        self._omit: dict[str, set[str]] = {}
        if presence:
            # Two rows have just one distinct removal, identical to "alone".
            if len(records) > 2:
                self._omit.update(
                    {f"without-{i:02d}": {alias} for i, alias in enumerate(records, 1) if alias != target}
                )
            self._omit["alone"] = set(records) - {target}
            probes.extend({"id": label, "kind": "invariant"} for label in self._omit)
        seen = {canonical(request)}
        for label, variant in negatives.items():
            raw = canonical(variant)
            require(type(variant) is dict and raw not in seen, "Use a distinct full request per denial")
            seen.add(raw)
            probes.append({"id": label, "kind": "deny", "expect_no_rows": True})
        self._shifts = {f"order-{i + 1:02d}": i for i in range(len(records))} if rotate else {name: 0}
        cases = [
            {
                "id": label,
                "tool": name,
                "args": request,
                "sources": [target],
                "expect": expected,
                "track_fetches": True,
                "probes": probes,
            }
            for label in self._shifts
        ]
        self._contract = bind_fixture({"format": SPEC, "name": name, "cases": cases}, fixture)

    @property
    def contract(self) -> Obj:
        """Return a fresh copy for pin() and review(). Do not publish raw fixtures."""
        return json.loads(freeze(self._contract))

    def _fixture(self, case, probe):
        data = json.loads(self._data)
        shift = self._shifts[case]
        records = data["records"]
        if shift:
            names = list(records)
            records = {n: records[n] for n in names[shift:] + names[:shift]}
        if probe in self._edits:
            alias = self._edits[probe]
            records[alias].update(data["edits"][alias])
        if probe in self._omit:
            records = {n: r for n, r in records.items() if n not in self._omit[probe]}
        request = data["denials"].get(probe, data["request"])
        return _connection(data, self._schema, records), request

    def capture(self, build: str, handler: Handler) -> Obj:
        """Run two passes against fresh databases. Captures contain private values."""
        require(callable(handler), "Provide a trusted Python lookup")

        def call(case, probe, _tool, _request):
            connection, request = self._fixture(case, probe)
            with connection as (db, log):
                try:
                    result = ok(handler(db, request))
                except self._refused:
                    result = denied()
                except (TimeoutError, LookupUnavailable):
                    result = unavailable()
                return _record(result, log)

        return capture(self._contract, build, call)

    async def capture_async(self, build: str, handler: AsyncHandler) -> Obj:
        """Await one handler at a time. Use the given connection on the event loop thread."""
        require(callable(handler), "Provide a trusted async Python lookup")

        async def call(case, probe, _tool, _request):
            connection, request = self._fixture(case, probe)
            with connection as (db, log):
                try:
                    result = ok(await handler(db, request))
                except self._refused:
                    result = denied()
                except (TimeoutError, LookupUnavailable):
                    result = unavailable()
                return _record(result, log)

        return await capture_async(self._contract, build, call)

    async def compare_async(self, reference: AsyncHandler, candidate: AsyncHandler) -> Obj:
        """Compare two sequential async replays, including independently observed rows."""
        return compare(
            self._contract,
            await self.capture_async("reference", reference),
            await self.capture_async("candidate", candidate),
        )

    def compare(self, reference: Handler, candidate: Handler) -> Obj:
        """Return the report without retaining private captures."""
        return compare(
            self._contract,
            self.capture("reference", reference),
            self.capture("candidate", candidate),
        )


def check_sqlite_handler(reference: Handler, candidate: Handler, **inputs) -> Obj:
    """Shortcut for SQLiteTrial(**inputs).compare(reference, candidate)."""
    return SQLiteTrial(**inputs).compare(reference, candidate)
