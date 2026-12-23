"""A small, editable integration for a trusted read-only Python function."""

from rowprobekit import LookupRefused, SQLiteTrial


def exact(db, request):
    if not request["allowed"]:
        raise LookupRefused()
    row = db.execute(
        "SELECT row_key, ready FROM records WHERE site=:site AND account=:account AND ticket=:ticket",
        request,
    ).fetchone()
    return {"ready": bool(row[1])}


def filtered(db, request):
    if not request["allowed"]:
        raise LookupRefused()
    # The status is correct, but this also brought another ticket into Python.
    rows = db.execute(
        "SELECT row_key, ready, ticket FROM records WHERE site=:site AND account=:account",
        request,
    ).fetchall()
    item = next(row for row in rows if row[2] == request["ticket"])
    return {"ready": bool(item[1])}


def trial():
    common = {"site": "north", "account": "A", "ready": False}
    request = {"site": "north", "account": "A", "ticket": "Q3", "allowed": True}
    return SQLiteTrial(
        name="pickup",
        records={"twin": {**common, "ticket": "Q9"}, "original": {**common, "ticket": "Q3"}},
        target="original",
        request=request,
        edits={"twin": {"ready": True}, "original": {"ready": True}},
        expected={"ready": False},
        changed={"ready": True},
        denials={"revoked": {**request, "allowed": False}},
    )


def run():
    check = trial()
    result = check.compare(exact, filtered)
    fixed = check.compare(exact, exact)
    print("Filtered:", result["verdict"], result["cases"][0]["after"]["findings"])
    print("Fixed:", fixed["verdict"])
    return result, fixed


if __name__ == "__main__":
    run()
