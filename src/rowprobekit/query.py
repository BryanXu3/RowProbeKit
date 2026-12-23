"""Turn a synthetic key fixture into a small, executable SQLite comparison.

This is a teaching adapter with a closed set of query shapes. It never reads
SQL or Python from the fixture. For application handlers use SQLiteTrial.
"""

from __future__ import annotations

import json
import re
from importlib.resources import files

from .key_audit import key_document
from .spec import Obj, freeze, loads, require
from .sqlite_handler import Handler, LookupRefused, SQLiteTrial, _identifier

METHODS = ("filter", "first", "exact", "unkeyed", "late", "companion")
SAMPLES = ("original", "same_after", "same_before", "changed_before")
MAX_PLAN = 12 * 1024
MAX_NEGATIVE_KEY = 3 * 1024
_RESERVED = {"rowid", "oid", "row_key"}


def pickup_fixture(sample: str = "same_before") -> Obj:
    """Match the four public, ordered fixtures in the offline workbench."""
    require(sample in SAMPLES, "Choose a known sample")
    parent = files("rowprobekit").joinpath("templates")
    plan = loads(parent.joinpath("pickup.keys.json").read_bytes())
    if sample != "original":
        twin = {"ticket": "Q9", "site": "north", "account": "acct-a", "ready": sample == "changed_before"}
        rows = plan["records"]
        plan["records"] = {**rows, "twin": twin} if sample == "same_after" else {"twin": twin, **rows}
    return {**plan, "omit": ["ticket"]}


def query_template() -> str:
    resource = files("rowprobekit").joinpath("templates", "starter_handler.py.txt")
    return resource.read_text(encoding="utf-8")


def _alternate(value):
    if type(value) is bool:
        return not value
    if type(value) is int:
        return 0 if value else 1
    return "edited" if value != "edited" else "original"


def _prepare(plan: Obj, omit: list[str] | None) -> Obj:
    # The audit API only focuses on actual omissions. An explicit [] in a
    # runnable example keeps every predicate, even when a saved plan drops one.
    keep_all = type(omit) is list and not omit
    audit = key_document(plan, omit=None if keep_all else omit)
    if keep_all or ("omit" in plan and "focus" not in audit):
        dropped = []
    elif "focus" in audit:
        dropped = audit["focus"]["omit"]
    else:
        dropped = audit["minimum"][0]["omit"]
    match, columns = audit["match"], audit["project"]
    require(
        len(columns) == 1 and columns[0] not in match,
        "The SQLite example needs one project column outside match",
    )
    names = [*match, *columns]
    folded = {s.lower() for s in names}
    require(
        all(_identifier(n) for n in names)
        and len(folded) == len(names)
        and not folded.intersection(_RESERVED),
        "Use distinct simple columns and reserve row_key, rowid and oid for the SQLite example",
    )
    rows = plan["records"]
    require(2 <= len(rows) <= 31, "The SQLite example uses 2–31 records")
    for field in names:
        kinds = {type(record[field]) for record in rows.values()}
        require(
            len(kinds) == 1 and kinds <= {bool, int, str},
            "Each SQLite example column needs one non-null type (text, boolean or integer)",
        )
    # Only selected columns enter the template or SQLite. Never copy unrelated values.
    result = {
        "format": plan["format"],
        "match": match,
        "unique": audit["unique"],
        "project": columns,
        "target": plan["target"],
        "records": {key: {f: record[f] for f in names} for key, record in rows.items()},
        "omit": dropped,
    }
    data = freeze(result)
    require(len(data) <= MAX_PLAN, "Keep the SQLite example's selected data within 12 KiB")
    return loads(data)


def _absent(rows: Obj, where: Obj) -> Obj:
    """Vary one predicate at a time, using a value already in its column.

    Each request keeps the session authorized. Skip real keys, even when
    the caller deliberately supplied them as competitors for a wide query.
    """
    require(len(freeze(where)) <= MAX_NEGATIVE_KEY, "Keep a no-match lookup key within 3 KiB")
    existing = {tuple(row[f] for f in where) for row in rows.values()}
    denied = {}
    for index, field in enumerate(where, 1):
        for record in rows.values():
            variant = {**where, field: record[field]}
            if tuple(variant.values()) not in existing:
                require(len(freeze(variant)) <= MAX_NEGATIVE_KEY, "Keep a no-match lookup key within 3 KiB")
                denied[f"absent-{index:02d}"] = {"where": variant, "allowed": True}
                break
    require(denied, "No unmatched single-field request can be built using existing values")
    return denied


def _statement(method: str, match: list[str], omitted: list[str], output: str) -> str:
    """Use bound parameters for *values*. Names come from validated public aliases only."""
    columns = [] if method == "unkeyed" else ["row_key"]
    if method == "filter":
        columns.extend(match)
    columns.append(output)
    projection = ", ".join(f'r."{name}"' for name in columns)
    kept = [name for name in match if name not in omitted]
    selected = kept if method in ("filter", "first") else match
    clauses = [f'r."{name}" = :{name}' for name in selected]
    if method == "companion":
        inner = ['p."row_key" <> r."row_key"', *(f'p."{n}" = r."{n}"' for n in kept)]
        clauses.append("EXISTS (SELECT 1 FROM records AS p WHERE " + " AND ".join(inner) + ")")
    predicate = " WHERE " + " AND ".join(clauses) if clauses else ""
    return f"SELECT {projection} FROM records AS r{predicate} ORDER BY r.rowid"


def _lookup(sql: str, method: str, output: str, boolean: bool) -> Handler:
    # Keep the oracle, raw fixture and expected row aliases out of the callable.
    def handler(db, request):
        if not request["allowed"] and method != "late":
            raise LookupRefused()
        where = request["where"]
        cursor = db.execute(sql, where)
        if method == "filter":
            rows = cursor.fetchall()
            row = next((r for r in rows if all(r[k] == v for k, v in where.items())), None)
        else:
            row = cursor.fetchone()
        if not request["allowed"] or row is None:
            raise LookupRefused()
        value = row[output]
        return {output: bool(value) if boolean else value}

    return handler


class QueryExample:
    """A small generated test for a trusted, single-output equality lookup.

    The fixture declares the target and correct field. The reference and
    candidate must independently meet this expectation. A clean run only
    covers this lookup and its enumerated conditions. Pass omit=[] to keep
    every predicate. Leaving it unset uses the saved choice or an audit default.
    Set rotate=True for cyclic insertion orders. Supply edits by record alias
    for domain-specific transitions of the one output column.
    """

    def __init__(
        self,
        plan: Obj,
        *,
        method: str = "filter",
        omit: list[str] | None = None,
        presence: bool = False,
        no_match: bool = False,
        rotate: bool = False,
        edits: Obj | None = None,
    ):
        require(type(method) is str and method in METHODS, "Select an available query method")
        require(type(no_match) is bool, "The no-match option must be boolean")
        self.no_match = no_match
        data = _prepare(plan, omit)
        self._frozen = freeze(data)
        self.method, self.presence = method, presence
        match, output = data["match"], data["project"][0]
        target, rows = data["target"], data["records"]
        record = rows[target]
        where = {field: record[field] for field in match}
        self.rotate = rotate
        self._custom = None
        if edits is None:
            edits = {k: {output: _alternate(r[output])} for k, r in rows.items()}
        else:
            require(type(edits) is dict and edits.keys() == rows.keys(), "Edit each record exactly once")
            require(
                all(
                    type(change) is dict
                    and change.keys() == {output}
                    and type(change[output]) is type(record[output])
                    for change in edits.values()
                ),
                "Change only the output column and keep its type",
            )
            # Freeze the caller's independent expectations before serializing a test.
            self._custom = freeze(edits)
            require(len(self._custom) <= MAX_PLAN, "Keep the output edits within 12 KiB")
            edits = loads(self._custom)
        self.output = output
        self.boolean = type(record[output]) is bool
        self.sql = _statement(method, match, data["omit"], output)
        self.reference = _lookup(_statement("exact", match, [], output), "exact", output, self.boolean)
        self.candidate = _lookup(self.sql, method, output, self.boolean)
        missing = _absent(rows, where) if no_match else {}
        self.absent_columns = tuple(match[int(label[-2:]) - 1] for label in missing)
        self.trial = SQLiteTrial(
            name="lookup",
            records=rows,
            target=target,
            request={"allowed": True, "where": where},
            edits=edits,
            expected={output: record[output]},
            changed=edits[target],
            denials={"revoked": {"allowed": False, "where": where}, **missing},
            presence=presence,
            rotate=rotate,
            row_style="row",
        )

    @property
    def fixture(self) -> Obj:
        """The private, reduced fixture in insertion order."""
        return loads(self._frozen)

    def compare(self, candidate: Handler | None = None) -> Obj:
        return self.trial.compare(self.reference, self.candidate if candidate is None else candidate)

    def test_script(self) -> str:
        """Return an editable private unittest. Encode all user inputs strictly as data."""

        # Encode inner JSON as ASCII first. Paired surrogates must be joined by
        # the JSON parser, not interpreted as separate Python code points.
        def literal(document):
            return json.dumps(json.dumps(document, ensure_ascii=True, separators=(",", ":")))

        data = {
            "FIXTURE": literal(self.fixture),
            "EDITS": "None" if self._custom is None else f"loads({literal(loads(self._custom))})",
        }
        # Fill both literals in one pass. Marker-like data never undergoes substitution.
        template = (
            query_template()
            .replace("@@METHOD@@", json.dumps(self.method))
            .replace("@@PRESENCE@@", repr(self.presence))
            .replace("@@NO_MATCH@@", repr(self.no_match))
            .replace("@@ROTATE@@", repr(self.rotate))
        )
        return re.sub(r"@@(FIXTURE|EDITS)@@", lambda token: data[token[1]], template)
