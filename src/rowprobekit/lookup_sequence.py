"""Combine per-record data changes with a fixed sequence of read-only SQLite requests.

The handler sees only a fresh test connection and business inputs, never a source
requirement or case label. Assertions concern returned values, not fetch counts.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import sqlite3
from collections import Counter
from collections.abc import Callable
from contextlib import AbstractContextManager, ExitStack, contextmanager
from importlib.resources import files

from .history import HistoryTrial
from .query import MAX_PLAN, _alternate, _lookup, _prepare, _statement
from .record import ok
from .spec import InputError, Obj, canonical, freeze, loads, require, valid_id
from .sqlite_handler import LookupRefused, LookupUnavailable, _connection, _declaration

Reader = Callable[[Obj], Obj]
Start = Callable[[sqlite3.Connection], Reader | AbstractContextManager[Reader]]
IMPLEMENTATIONS = ("shared", "repeat", "late", "safe")
PAIRS = (
    ("first", "next"),
    ("first", "first", "next"),
    ("next", "first"),
    ("next", "next", "first"),
    ("next", "stop"),
    ("next", "next", "stop"),
)


def _collision(fixture: Obj, prime: str | None) -> str:
    target, rows = fixture["target"], fixture["records"]
    if prime is not None:
        require(valid_id(prime) and prime in rows and prime != target, "Use a distinct priming record")
        return prime
    key = [f for f in fixture["match"] if f not in fixture["omit"]]
    output = fixture["project"][0]
    selected = [
        name for name, row in rows.items() if name != target and all(row[k] == rows[target][k] for k in key)
    ]
    require(bool(selected), "No collision in this fixture. Pick a priming record explicitly or change omit")
    return next((k for k in selected if rows[k][output] == rows[target][output]), selected[0])


def _fixture_edits(data: Obj, edits: Obj | None) -> Obj:
    rows, field = data["records"], data["project"][0]
    if edits is None:
        return {k: {field: _alternate(row[field])} for k, row in rows.items()}
    encoded = freeze(edits)
    require(len(encoded) <= MAX_PLAN, "Keep the output edits within 12 KiB")
    edits = loads(encoded)
    require(
        edits.keys() == rows.keys()
        and all(
            type(change) is dict
            and change.keys() == {field}
            and type(change[field]) is type(rows[k][field])
            and change[field] != rows[k][field]
            for k, change in edits.items()
        ),
        "Assign each record a distinct replacement of the same output type",
    )
    return edits


def _materialize(data: Obj, prime: str, changes: Obj) -> tuple[dict[str, Obj], HistoryTrial]:
    target, rows, field = data["target"], data["records"], data["project"][0]
    steps, paths, snapshots = [], [], {}
    for label, changed in (("base", None), ("editFirst", prime), ("editNext", target)):
        snapshot = dict(rows)
        if changed is not None:
            snapshot[changed] = {**rows[changed], **changes[changed]}
        # Insertion order is observable in SQLite. Bind it explicitly, even
        # though canonical JSON normally ignores object order.
        stamp = hashlib.sha256(
            canonical(
                {
                    "rows": [[k, v] for k, v in snapshot.items()],
                    "match": data["match"],
                    "project": data["project"],
                    "omit": data["omit"],
                    "unique": data["unique"],
                }
            )
        ).hexdigest()
        snapshots[stamp] = snapshot
        for alias, owner in (("first", prime), ("next", target), ("stop", target)):
            row = snapshot[owner]
            lookup = {"allowed": alias != "stop", "where": {f: row[f] for f in data["match"]}}
            step = {"id": label + "-" + alias, "request": {"snapshot": stamp, "lookup": lookup}}
            if alias == "stop":
                step["deny"] = True
            else:
                step["expect"] = {field: row[field]}
            steps.append(step)
        paths.extend([[label + "-" + alias for alias in path] for path in PAIRS])
    trial = HistoryTrial(
        {"format": "rowprobekit/history-plan-v1", "name": "lookup-sequence", "steps": steps, "paths": paths}
    )
    return snapshots, trial


def _callable(value):
    if inspect.iscoroutine(value):
        value.close()
    require(callable(value) and not inspect.isawaitable(value), "Use a synchronous lookup factory")
    return value


class LookupSequence:
    """Check one priming record and the requested record in three test datasets.

    A factory receives one in-memory connection per path. It returns a synchronous
    lookup(request) yielding a plain dict. For explicit refusals raise LookupRefused.
    Each lookup receives only 'allowed' and 'where'. Optional context managers
    own application resources until the last call. The adapter closes the connection.
    """

    def __init__(
        self,
        fixture: Obj,
        *,
        prime: str | None = None,
        edits: Obj | None = None,
        method: str = "shared",
        omit: list[str] | None = None,
    ):
        require(type(method) is str and method in IMPLEMENTATIONS, "Choose shared, repeat, late or safe")
        data = _prepare(fixture, omit)
        self._data = data
        self._prime = _collision(data, prime)
        self._changes = _fixture_edits(data, edits)
        self._schema = _declaration(data["records"], self._changes, "records", "row_key")
        self._snapshots, self._trial = _materialize(data, self._prime, self._changes)
        self._method = method
        self._sql = _statement("unkeyed", data["match"], [], data["project"][0])

    @property
    def trial(self) -> HistoryTrial:
        return self._trial

    @property
    def prime(self) -> str:
        """Selected private record alias. Keep it out of public labels."""
        return self._prime

    @property
    def method(self) -> str:
        return self._method

    @property
    def sql(self) -> str:
        """The sample reads only the business field. It selects no row identifier."""
        return self._sql

    def sample(self, db: sqlite3.Connection, *, method: str | None = None) -> Reader:
        """Create one local demonstration service. SQL always keeps the full predicate."""
        method = self._method if method is None else method
        require(type(method) is str and method in (*IMPLEMENTATIONS, "control"), "Unknown sample")
        fields = self._data["match"]
        output = self._data["project"][0]
        use_bool = type(self._data["records"][self._prime][output]) is bool
        fetch = _lookup(self._sql, "exact", output, use_bool)
        kept = (
            [f for f in fields if f not in self._data["omit"]] if method in ("shared", "repeat") else fields
        )
        memo = {}
        count = Counter()

        def read(request):
            where = request["where"]
            key = tuple(where[f] for f in kept)
            full = tuple(where[f] for f in fields)
            if method != "late" and not request["allowed"]:
                raise LookupRefused()
            if method != "control" and key in memo:
                return dict(memo[key])
            answer = fetch(db, request)
            count[full] += 1
            if method != "control" and (method != "repeat" or count[full] >= 2):
                memo[key] = answer.copy()
            return answer

        return read

    def capture(self, build: str, factory: Start) -> Obj:
        """Collect private observations. Never share these files as receipts."""

        @contextmanager
        def start():
            stamp = None
            handler = None
            with ExitStack() as stack:

                def read(envelope):
                    nonlocal handler, stamp
                    if handler is None:
                        stamp = envelope["snapshot"]
                        db, _ = stack.enter_context(
                            _connection(
                                {"table": "records", "key": "row_key", "row_style": "row"},
                                self._schema,
                                self._snapshots[stamp],
                            )
                        )
                        try:
                            instance = factory(db)
                            if isinstance(instance, AbstractContextManager):
                                instance = stack.enter_context(instance)
                            handler = _callable(instance)
                        except (LookupRefused, LookupUnavailable, TimeoutError):
                            # A setup error is never a business decision.
                            raise InputError("Unable to initialize the lookup") from None
                    require(stamp == envelope["snapshot"], "A sequence cannot mix test databases")
                    result = handler(envelope["lookup"])
                    if inspect.iscoroutine(result):
                        result.close()
                    require(type(result) is dict, "Return a plain reply object")
                    return ok(result)

                yield read

        return self._trial.capture(build, start)

    def compare(
        self,
        candidate: Start | None = None,
        *,
        reference: Start | None = None,
        before: str = "control",
        after: str | None = None,
    ) -> Obj:
        if after is None:
            after = self.method if candidate is None else "candidate"
        require(
            valid_id(before) and valid_id(after) and before != after, "Choose distinct public build aliases"
        )
        control = self.capture(
            before, reference if reference is not None else lambda db: self.sample(db, method="control")
        )
        observed = self.capture(after, candidate if candidate is not None else self.sample)
        return self._trial.assess(control, observed)

    def test_script(self) -> str:
        """Private test. Emit serialized inputs once so data cannot act as a template."""
        payload = {"fixture": self._data, "prime": self._prime, "edits": self._changes}
        literal = json.dumps(json.dumps(payload, ensure_ascii=True, separators=(",", ":")))
        template = sequence_template()
        return template.replace("@@METHOD@@", json.dumps(self.method)).replace("@@INPUT@@", literal)


def sequence_template() -> str:
    """One runner for public exercises and browser-generated private fixtures."""
    template = (
        files("rowprobekit").joinpath("templates", "starter_sequence.py.txt").read_text(encoding="utf-8")
    )
    common = (
        files("rowprobekit").joinpath("templates", "starter_history.py.txt").read_text(encoding="utf-8")
    )
    marker = "class HistoryTest("
    require(common.count(marker) == 1, "Missing test runner")
    return template + "\n" + marker + common.split(marker, 1)[1]
