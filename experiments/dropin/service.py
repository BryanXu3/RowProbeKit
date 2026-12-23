"""Read-only reservation lookups for the local desk."""

from collections.abc import Callable

from policy import NoAccess

_MATCH = " FROM reservations WHERE desk=:desk AND member=:member AND ref=:ref"
_DETAIL = "SELECT rid, state" + _MATCH
_PREFERRED = """
    SELECT state, rid FROM reservations
    WHERE desk=:desk AND member=:member
    ORDER BY (ref=:ref) DESC, rid
"""


def _authorize(request):
    if not request["active"] or request["member"] != request["actor"]:
        raise NoAccess()


def _state(db, request):
    return db.execute(_DETAIL, request).fetchone()[1]


def handlers() -> dict[str, Callable]:
    def c01(db, request):
        _authorize(request)
        cursor = db.cursor()
        cursor.execute(_PREFERRED, request)
        batch = cursor.fetchmany(1)
        return {"state": batch[0][0]}

    def c02(db, request):
        _authorize(request)
        entries = db.execute(
            "SELECT rid, member, state FROM reservations WHERE desk=:desk AND ref=:ref",
            request,
        ).fetchall()
        for entry in entries:
            if entry[1] == request["member"]:
                return {"state": entry[2]}
        raise NoAccess()

    def c03(db, request):
        _authorize(request)
        row = db.execute("SELECT state" + _MATCH, request).fetchone()
        return {"state": row[0]}

    def c04(db, request):
        pending = db.execute(_DETAIL, request)
        _authorize(request)
        return {"state": pending.fetchone()[1]}

    def c05(db, request):
        _authorize(request)
        return {"state": _state(db, request), "ref": request["ref"]}

    def c06(db, request):
        if request["actor"] != request["member"]:
            raise TimeoutError()
        _authorize(request)
        return {"state": _state(db, request)}

    def c07(db, request):
        _authorize(request)
        cursor = db.cursor()
        cursor.execute(_PREFERRED, request)
        batch = cursor.fetchmany(2)
        return {"state": batch[0][0]}

    def c08(db, request):
        _authorize(request)
        key = next(db.execute("SELECT rid" + _MATCH, request))[0]
        cursor = db.cursor()
        cursor.execute("SELECT state, rid FROM reservations WHERE rid=?", (key,))
        (detail,) = cursor.fetchall()
        return {"state": detail[0]}

    def c09(db, request):
        row = db.execute(_DETAIL, request).fetchone()
        _authorize(request)
        return {"state": row[1]}

    def c10(db, request):
        _authorize(request)
        cursor = db.execute("SELECT rid, state, reservations.*" + _MATCH, request)
        return {"state": next(cursor)[1]}

    def c11(db, request):
        if request["member"] != request["actor"]:
            raise NoAccess()
        return {"state": _state(db, request)}

    def c12(db, request):
        cursor = db.cursor()
        cursor.execute(_DETAIL + " AND :active=1 AND member=:actor", request)
        rows = cursor.fetchall()
        if not rows:
            raise NoAccess()
        return {"state": rows[0][1]}

    def c13(db, request):
        _authorize(request)
        state = _state(db, request)
        return {"state": "held" if state == "ready" else state}

    def c14(db, request):
        _authorize(request)
        for row in db.cursor().execute(_PREFERRED, request):
            return {"state": row[0]}
        raise NoAccess()

    def c15(db, request):
        _authorize(request)
        state = _state(db, request)
        if state == "ready":
            raise TimeoutError()
        return {"state": state}

    def c16(db, request):
        _authorize(request)
        state = db.execute("SELECT state" + _MATCH, request).fetchone()[0]
        return {"state": "held" if state == "ready" else state}

    def c17(db, request):
        _authorize(request)
        if not request.get("is_staff", False):
            raise NoAccess()
        return {"state": _state(db, request)}

    def c18(db, request):
        _authorize(request)
        cursor = db.cursor()
        cursor.execute("SELECT member" + _MATCH, request)
        if cursor.fetchone()[0] != request["actor"]:
            raise NoAccess()
        cursor.execute(_DETAIL, request)
        return {"state": cursor.fetchone()[1]}

    def c19(db, request):
        if not request["active"]:
            raise TimeoutError()
        if request["actor"] != request["member"]:
            return {}
        return {"state": _state(db, request)}

    def c20(db, request):
        _authorize(request)
        query = (
            _DETAIL
            + """
            AND EXISTS (
                SELECT 1 FROM reservations AS companion
                WHERE companion.desk=:desk AND companion.member=:member
                  AND companion.ref<>:ref
            )
        """
        )
        row = db.execute(query, request).fetchone()
        if row is None:
            raise NoAccess()
        return {"state": row[1]}

    return {
        lookup.__name__: lookup
        for lookup in (
            c01,
            c02,
            c03,
            c04,
            c05,
            c06,
            c07,
            c08,
            c09,
            c10,
            c11,
            c12,
            c13,
            c14,
            c15,
            c16,
            c17,
            c18,
            c19,
            c20,
        )
    }
