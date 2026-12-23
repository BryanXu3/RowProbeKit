"""A reviewed test fixture for an existing, read-only SQLite lookup."""

TABLE = "reservations"
KEY = "rid"
TARGET = "chosen"
ROWS = {
    "also_mine": {"desk": "north", "member": "m1", "ref": "p7", "state": "held"},
    "other_desk": {"desk": "south", "member": "m1", "ref": "p3", "state": "held"},
    "other_member": {"desk": "north", "member": "m2", "ref": "p3", "state": "held"},
    "chosen": {"desk": "north", "member": "m1", "ref": "p3", "state": "held"},
}
REQUEST = {"desk": "north", "member": "m1", "ref": "p3", "actor": "m1", "active": True}
DENIALS = {
    "inactive": {**REQUEST, "active": False},
    "unrelated": {**REQUEST, "actor": "m2"},
}
EXPECTED = {"state": "held"}
CHANGED = {"state": "ready"}
EDITS = {row: {"state": "ready"} for row in ROWS}


class NoAccess(Exception):
    """Dedicated business refusal, not a timeout or infrastructure error."""


def original(db, request):
    """The reviewed implementation. Uses the supplied connection as-is."""
    if not request["active"] or request["actor"] != request["member"]:
        raise NoAccess()
    row = db.execute(
        "SELECT rid, state FROM reservations WHERE desk=:desk AND member=:member AND ref=:ref",
        request,
    ).fetchone()
    return {"state": row[1]}
