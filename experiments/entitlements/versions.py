"""Ten deterministic implementations of the synthetic review query."""

__all__ = ["VARIANTS"]

_DIMENSIONS = ("subject", "app", "feature", "field", "action", "region")


def _matches(row, request, dimensions=_DIMENSIONS):
    return all(row[key] == request[key] for key in dimensions)


def _query(covered, *, deny_as_uncovered=False):
    def preview(rows, request, reviewer_active) -> dict | None:
        if not reviewer_active:
            return {"covered": False} if deny_as_uncovered else None
        return {"covered": covered(rows, request)}

    return preview


def _without_region(rows, request):
    keys = ("subject", "app", "feature", "field", "action")
    return any(row["active"] and _matches(row, request, keys) for row in rows.values())


def _first_per_role(rows, request):
    seen = set()
    for row in rows.values():
        if not row["active"]:
            continue
        key = (row["subject"], row["app"], row["role"])
        if key in seen:
            continue
        seen.add(key)
        if _matches(row, request):
            return True
    return False


def preview(rows, request, reviewer_active) -> dict | None:
    if not reviewer_active:
        return None
    for row in rows.values():
        if row["active"] and {key: row[key] for key in request} == request:
            return {"covered": True}
    return {"covered": False}


def _exactly_one(rows, request):
    return sum(row["active"] and _matches(row, request) for row in rows.values()) == 1


def _joined_key(rows, request):
    keys = ("subject", "field", "action", "region")
    target = request["app"] + request["feature"]
    return any(
        row["active"] and row["app"] + row["feature"] == target and _matches(row, request, keys)
        for row in rows.values()
    )


def _complete(rows, request):
    return any(row["active"] and _matches(row, request) for row in rows.values())


def _include_inactive(rows, request):
    return any(_matches(row, request) for row in rows.values())


def _fold_action(rows, request):
    keys = ("subject", "app", "feature", "field", "region")
    target = request["action"].casefold()
    return any(
        row["active"] and row["action"].casefold() == target and _matches(row, request, keys)
        for row in rows.values()
    )


def _by_role(rows, request):
    resources = set()
    operations = set()
    for row in rows.values():
        if not row["active"] or not _matches(row, request, ("subject", "app")):
            continue
        if _matches(row, request, ("feature", "field")):
            resources.add(row["role"])
        if _matches(row, request, ("action", "region")):
            operations.add(row["role"])
    return bool(resources & operations)


VARIANTS = {
    "v01": _query(_without_region),
    "v02": _query(_first_per_role),
    "v03": preview,
    "v04": _query(_exactly_one),
    "v05": _query(_joined_key),
    "v06": _query(_complete, deny_as_uncovered=True),
    "v07": _query(_include_inactive),
    "v08": _query(_complete),
    "v09": _query(_fold_action),
    "v10": _query(_by_role),
}
