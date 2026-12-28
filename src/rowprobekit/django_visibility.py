"""A synchronous, local regression check for an already configured Django reader."""

import re
from enum import Enum
from inspect import iscoroutine
from numbers import Number

__all__ = ["check_visibility", "selected_row"]

_SELECT = re.compile(r"\s*SELECT\b", re.ASCII | re.IGNORECASE)
_OMITTED = object()


class _Count:
    """Count successful plain SELECTs. Never save a statement, parameter or result."""

    def __init__(self, raw, initial):
        self.raw = raw
        self.state = initial
        self.changed = False
        self.selects = 0
        self.unknown = self.failed = False

    def __call__(self, execute, sql, params, many, context):
        # A commit before execute() may be hidden by the next implicit BEGIN.
        before = _transaction(self.raw)
        if before != self.state:
            self.changed = True
        if many or type(sql) is not str or not _SELECT.match(sql):
            self.unknown = True
        try:
            result = execute(sql, params, many, context)
        except Exception:
            self.failed = True
            raise
        self.state = _transaction(self.raw)
        if self.state != before and (before, self.state) != ("IDLE", "INTRANS"):
            self.changed = True
        if not self.unknown:
            self.selects += 1
        return result


def _row(value):
    """Only plain scalar pairs participate in comparisons, including their types."""
    if type(value) is not tuple or len(value) != 2:
        return False
    key, reply = value
    return (type(key) is int or (type(key) is str and bool(key.strip()))) and (
        type(reply) is int or type(reply) is str
    )


def _comparable(value, target):
    return _row(value) and type(value[0]) is type(target[0]) and type(value[1]) is type(target[1])


def _compare(value, expected, index):
    if type(value) is not tuple or len(value) != 2:
        return "unknown"
    item = value[index]
    if type(item) is not type(expected[index]) or (index == 0 and type(item) is str and not item.strip()):
        return "unknown"
    return "match" if item == expected[index] else "different"


def _call(fn):
    value = fn()
    if iscoroutine(value):
        value.close()
        return None
    return value


def _valid_keys(keys, target):
    return type(keys) is tuple and all(
        type(key) is type(target[0]) and (type(key) is int or key.strip()) for key in keys
    )


def selected_row(rows, events, *, rendered, direct):
    """Bind one terminal output to one previously materialized object, without querying.

    Supply private tuples of (object, loaded key) and (object, formatted reply)
    from this lookup only. Set direct=True only for a verified terminal formatter.
    Pass distinct, stable record objects. A shared scalar or singleton cannot
    identify a row. The normalized reply must match the final output.
    None means unverified.
    """
    if direct is not True or type(rows) is not tuple or type(events) is not tuple or len(events) != 1:
        return None
    event = events[0]
    if type(event) is not tuple or len(event) != 2:
        return None
    chosen, value = event
    if (
        chosen is None
        or chosen is Ellipsis
        or chosen is NotImplemented
        or issubclass(type(chosen), (str, bytes, bytearray, memoryview, Number, Enum))
    ):
        return None
    result = None
    for entry in rows:
        if type(entry) is not tuple or len(entry) != 2:
            return None
        if chosen is entry[0]:
            if result is not None:
                return None
            result = entry[1], value
    if not _row(result) or type(value) is not type(rendered) or value != rendered:
        return None
    return result


def _diagnose(value, issue, previous, expected, facts):
    if issue:
        return "review", issue
    if facts["reader"] == "previous" and value == previous:
        return "fail", "reader_behind"
    if facts["reader"] != "current":
        return "review", "reader_conflict"
    if value == expected:
        return "pass", "current"
    if value == previous and (facts["selects"] == 0 or facts.get("fetched_rows") == 0):
        return "fail", "reuse_possible"
    return "fail", "wrong_origin" if value[0] != expected[0] else "wrong_reply"


def _combine(declared, selected):
    for side, other, why in ((declared, selected, "wrong_claim"), (selected, declared, "wrong_selection")):
        if side[0] == "fail" and other[0] == "pass":
            return "fail", why
        if side[1] == "wrong_origin" and other[1] == "wrong_reply":
            return "fail", why
    return max(
        (declared, selected), key=lambda result: ("pass", "review", "fail", "error").index(result[0])
    )


def _transaction(raw):
    """Read optional driver state without querying, opening or resetting the connection."""
    active = getattr(raw, "in_transaction", None)
    if type(active) is bool:
        return "INTRANS" if active else "IDLE"
    status = getattr(getattr(raw, "info", None), "transaction_status", None)
    return getattr(status, "name", None)


def check_visibility(
    connection,
    *,
    previous,
    expected,
    committed,
    lookup,
    probe,
    corroborate=None,
    fetched_keys=None,
    selected=_OMITTED,
):
    """Check one post-commit lookup on the caller's open reader. Only pass clears the gate.

    Each private observation is a (source, reply) tuple of plain int or str values.
    Supply committed from a trusted independent read after a confirmed commit, or
    None when unconfirmed. The caller owns the write, isolation and transaction.
    lookup() and probe() must finish their reads before returning. An optional
    corroborate() supplies an independent SELECT count for the lookup alone.
    Optional fetched_keys() reads a trusted, complete tuple of target keys
    delivered during lookup. Return () for observed zero or None for unknown.
    Pass selected() to check the declared pair and an independently observed
    final (source, reply) pair in the same lookup. This requires fetched_keys.
    Use selected_row to verify a terminal formatter. Explicit None is missing
    evidence. Only omitting selected opts out. All observers must be passive.
    Seal the cursor log when lookup returns. No callback may advance a live
    iterator, end a transaction, or replace a reader. Driver state checks at
    callback boundaries cannot detect every change within a callback.
    Never reconstruct keys from application output, SQL, query counts or
    the subsequent probe.

    Returns a redacted dictionary of labels and counts. A requested log adds
    fetched_rows. Requesting selection adds declared and selected diagnoses.
    Missing evidence requires review unless the other side proves a failure.
    A callback failure is an error. Set timeouts on your driver or fixture.
    """
    paired = selected is not _OMITTED
    facts = {
        "commit": "unknown",
        "origin": "unknown",
        "reply": "unknown",
        "reader": "unknown",
        "selects": None,
        "probe_selects": None,
        "corroboration": "not_requested" if corroborate is None else "unknown",
    }
    if fetched_keys is not None or paired:
        facts["fetched_rows"] = None
    if paired:
        for name in ("declared", "selected"):
            facts[name] = {"origin": "unknown", "reply": "unknown"}

    def finish(verdict, finding):
        if paired:
            for name in ("declared", "selected"):
                facts[name].setdefault("verdict", verdict)
                facts[name].setdefault("finding", finding)
        return {"verdict": verdict, "finding": finding, **facts}

    if not _row(expected):
        return finish("review", "target_unknown")
    if not _comparable(committed, expected):
        return finish("review", "commit_unknown")
    if committed != expected:
        facts["commit"] = "different"
        return finish("review", "commit_conflict")
    facts["commit"] = "match"
    if not _comparable(previous, expected):
        return finish("review", "previous_unknown")

    stage = "connection"
    try:
        raw = connection.connection
        if raw is None or getattr(connection, "closed_in_transaction", False):
            return finish("review", "reader_unopened")
        boundary = connection.in_atomic_block, connection.get_autocommit()

        def observe(name, callback, field=None):
            """Measure a single read, or require a passive observer when field is absent."""
            nonlocal stage
            if not callable(callback):
                return None, finish("review", name + "_unknown")
            before = _transaction(raw)
            if before not in (None, "IDLE", "INTRANS"):
                return None, finish("review", "reader_changed")
            stage = "observer"
            counter = _Count(raw, before)
            with connection.execute_wrapper(counter):
                stage = name
                value = _call(callback)
                stage = "observer"
            if counter.failed:
                return None, finish("error", "execution_error")
            if counter.unknown:
                return None, finish("review", "query_unknown")
            stage = "connection"
            if (
                connection.connection is not raw
                or getattr(connection, "closed_in_transaction", False)
                or (connection.in_atomic_block, connection.get_autocommit()) != boundary
            ):
                return None, finish("review", "reader_changed")
            # A state change outside an observed statement invalidates the
            # original read boundary, even if the callback restores its settings.
            if counter.changed or _transaction(raw) != counter.state:
                return None, finish("review", "reader_changed")
            if field is not None:
                facts[field] = counter.selects
            elif counter.selects:
                return None, finish("review", "observer_query")
            return value, None

        observed, stop = observe("lookup", lookup, "selects")
        if stop:
            return stop
        facts["origin"] = _compare(observed, expected, 0)
        facts["reply"] = _compare(observed, expected, 1)
        witnessed = None
        if paired:
            facts["declared"].update(origin=facts["origin"], reply=facts["reply"])
        keys = None
        if fetched_keys is not None:
            keys, stop = observe("fetch", fetched_keys)
            if stop:
                return stop
            if not _valid_keys(keys, expected):
                return finish("review", "fetch_unknown")
            facts["fetched_rows"] = len(keys)
        if paired:
            if callable(selected):
                witnessed, stop = observe("selection", selected)
                if stop:
                    return stop
            facts["selected"].update(
                origin=_compare(witnessed, expected, 0), reply=_compare(witnessed, expected, 1)
            )
            if fetched_keys is None:
                return finish("review", "fetch_unknown")
        if not paired and "unknown" in (facts["origin"], facts["reply"]):
            return finish("review", "lookup_unknown")
        if corroborate is not None:
            other, stop = observe("corroboration", corroborate)
            if stop:
                return stop
            if type(other) is not int or other < 0:
                return finish("review", "query_unknown")
            if other != facts["selects"]:
                facts["corroboration"] = "different"
                return finish("review", "query_conflict")
            facts["corroboration"] = "match"

        def issue(value, unknown):
            if not _comparable(value, expected):
                return unknown
            if keys and (not facts["selects"] or value[0] not in keys):
                return "fetch_conflict"
            if keys == () and value != previous:
                return "fetch_conflict"
            return None

        claim_issue = issue(observed, "lookup_unknown")
        selection_issue = issue(witnessed, "selection_unknown")
        if not claim_issue or (paired and not selection_issue):
            visible, stop = observe("probe", probe, "probe_selects")
            if stop:
                return stop
            if facts["probe_selects"] != 1:
                return finish("review", "probe_unverified")
            if not _comparable(visible, expected):
                return finish("review", "probe_unknown")
            facts["reader"] = (
                "current" if visible == expected else "previous" if visible == previous else "other"
            )
    except TimeoutError:
        return finish("error", stage + "_timeout")
    except Exception:  # noqa: BLE001 - never expose private data carried by a driver or callback error.
        return finish("error", stage + "_error")

    claim = _diagnose(observed, claim_issue, previous, expected, facts)
    if not paired:
        return finish(*claim)
    choice = _diagnose(witnessed, selection_issue, previous, expected, facts)
    facts["declared"].update(verdict=claim[0], finding=claim[1])
    facts["selected"].update(verdict=choice[0], finding=choice[1])
    return finish(*_combine(claim, choice))
