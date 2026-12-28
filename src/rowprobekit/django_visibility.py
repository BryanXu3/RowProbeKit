"""A synchronous, local regression check for an already configured Django reader."""

import re
from inspect import iscoroutine

__all__ = ["check_visibility"]

_SELECT = re.compile(r"\s*SELECT\b", re.ASCII | re.IGNORECASE)


class _Count:
    """Count successful plain SELECTs. Never save a statement, parameter or result."""

    def __init__(self):
        self.selects = 0
        self.unknown = self.failed = False

    def __call__(self, execute, sql, params, many, context):
        if many or type(sql) is not str or not _SELECT.match(sql):
            self.unknown = True
        try:
            result = execute(sql, params, many, context)
        except Exception:
            self.failed = True
            raise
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


def check_visibility(
    connection, *, previous, expected, committed, lookup, probe, corroborate=None, fetched_keys=None
):
    """Check one post-commit lookup on the caller's open reader. Only pass clears the gate.

    Each private observation is a (source, reply) tuple of plain int or str values.
    Supply committed from a trusted independent read after a confirmed commit, or
    None when unconfirmed. The caller owns the write, isolation and transaction.
    lookup() and probe() must finish their reads before returning. An optional
    corroborate() supplies an independent SELECT count for the lookup alone.
    Optional fetched_keys() reads a trusted, complete tuple of target keys
    delivered during lookup. Return () for observed zero or None for unknown.
    Both observers must be passive. Never reconstruct keys from application
    output, SQL, query counts or the subsequent probe.

    Returns a redacted dictionary of labels and counts. A requested log adds
    fetched_rows. Missing or conflicting evidence requires review. A callback
    failure is an error. Set timeouts on your own driver or fixture.
    """
    facts = {
        "commit": "unknown",
        "origin": "unknown",
        "reply": "unknown",
        "reader": "unknown",
        "selects": None,
        "probe_selects": None,
        "corroboration": "not_requested" if corroborate is None else "unknown",
    }
    if fetched_keys is not None:
        facts["fetched_rows"] = None

    def finish(verdict, finding):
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
            stage = "observer"
            counter = _Count()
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
        if fetched_keys is not None:
            keys, stop = observe("fetch", fetched_keys)
            if stop:
                return stop
            if not _valid_keys(keys, expected):
                return finish("review", "fetch_unknown")
            facts["fetched_rows"] = len(keys)
        if "unknown" in (facts["origin"], facts["reply"]):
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
        if fetched_keys is not None:
            if keys and (not facts["selects"] or observed[0] not in keys):
                return finish("review", "fetch_conflict")
            if not keys and observed != previous:
                return finish("review", "fetch_conflict")

        visible, stop = observe("probe", probe, "probe_selects")
        if stop:
            return stop
        if facts["probe_selects"] != 1:
            return finish("review", "probe_unverified")
        if not _comparable(visible, expected):
            return finish("review", "probe_unknown")
    except TimeoutError:
        return finish("error", stage + "_timeout")
    except Exception:  # noqa: BLE001 - never expose private data carried by a driver or callback error.
        return finish("error", stage + "_error")

    if visible == expected:
        facts["reader"] = "current"
    elif visible == previous:
        facts["reader"] = "previous"
        if observed != previous:
            return finish("review", "reader_conflict")
        return finish("fail", "reader_behind")
    else:
        facts["reader"] = "other"
        return finish("review", "reader_conflict")
    if observed == expected:
        return finish("pass", "current")
    if observed == previous and (facts["selects"] == 0 or facts.get("fetched_rows") == 0):
        return finish("fail", "reuse_possible")
    return finish("fail", "wrong_origin" if facts["origin"] == "different" else "wrong_reply")
