"""Count rows crossing a trusted fixture boundary, separately from key coverage."""

from __future__ import annotations

from .spec import MAX_FETCHES, Obj, keys, require, valid_id, validate_observation


def observed(result: Obj, rows: list[str | None], *, complete: bool = True) -> Obj:
    """Attach an independent fetch log to ok(), denied() or unavailable().

    One item per row actually delivered to the application. None represents
    a row whose identity the observer could not determine. An empty, complete
    list is positive evidence of zero rows. Omit this wrapper when unobserved.
    Raw IDs stay in the private capture. Reports contain counts only.
    """
    validate_observation(result)
    require("fetch" not in result and "sources" not in result, "Attach row evidence once")
    require(type(rows) is list and len(rows) <= MAX_FETCHES, "Too many fetched rows")
    require(type(complete) is bool, "Specify observer completeness as a boolean")
    require(all(x is None or valid_id(x) for x in rows), "Use a row alias or None")
    return {
        **result,
        "fetch": {
            "count": len(rows),
            "unknown": rows.count(None),
            "keys": sorted({x for x in rows if x is not None}),
            "complete": complete,
        },
    }


def project(row: Obj | None, allowed: set[str]) -> Obj | None:
    """Preserve missing attempts and missing observers as distinct states."""
    if row is None:
        return None
    result = {"status": row["status"]}
    if "fetch" in row:
        log = row["fetch"]
        labels = set(log["keys"])
        result.update(
            count=log["count"],
            unknown=log["unknown"],
            matched=len(labels & allowed),
            other=len(labels - allowed),
            complete=log["complete"],
        )
    return result


def assess(slots: list[Obj | None], needed: int) -> tuple[str, list[str]]:
    """Derive the row verdict using only information that survives redaction.

    A forbidden row proves a violation even on a timeout. A missing identity
    cannot rescue an impossible match. With an empty-row rule, knowing the
    number of fetched rows is sufficient even if their keys are missing.
    """
    require(type(slots) is list and len(slots) == 2, "Use two observation slots")
    missing = wrong = uncertain = False
    for item in slots:
        if item is None:
            uncertain = True
            continue
        require(
            type(item) is dict and item.get("status") in ("ok", "denied", "unavailable"),
            "Invalid fetch status",
        )
        if "count" not in item:
            keys(item, {"status"})
            missing = True
            continue
        keys(item, {"status", "count", "unknown", "matched", "other", "complete"})
        count, unknown, matched, other = (item[k] for k in ("count", "unknown", "matched", "other"))
        require(
            all(type(n) is int and 0 <= n <= MAX_FETCHES for n in (count, unknown, matched, other))
            and type(item["complete"]) is bool
            and matched <= needed,
            "Invalid observation counters",
        )
        known = count - unknown
        require(
            known >= matched + other and (known > 0) == (matched + other > 0),
            "Inconsistent number of distinct rows",
        )
        complete = item["complete"]
        if not complete:
            missing = True
        if needed == 0:
            wrong |= count > 0
            continue
        if unknown:
            missing = True
        wrong |= other > 0
        if item["status"] == "ok":
            wrong |= complete and matched + unknown < needed
        elif matched < needed:
            # There was no successful result for which all target rows were required.
            uncertain = True
    issues = []
    if missing:
        issues.append("SOURCE_MISSING")
    if wrong:
        issues.append("SOURCE_MISMATCH")
    return ("different" if wrong else "unknown" if missing or uncertain else "match"), issues


def validate_slots(world: Obj, expected_rows: int) -> None:
    """Cross-check attempt status, call count, availability and redacted selection."""
    slots = world["fetches"]
    deny = world["kind"] == "deny"
    require(not deny or world.get("expect_no_rows") is True, "Missing tracked refusal policy")
    source, findings = assess(slots, 0 if deny else expected_rows)
    flags = set(world["codes"])
    require(
        world["source"] == source and (flags & {"SOURCE_MISSING", "SOURCE_MISMATCH"}) == set(findings),
        "Inconsistent selection evidence",
    )
    statuses = [row["status"] for row in slots if row is not None]
    require(
        len(statuses) == world["calls"] and ("unavailable" in statuses) == ("UNAVAILABLE" in flags),
        "Fetch attempt states and calls disagree",
    )
    if world["status"] != "unknown":
        require(statuses == [world["status"]] * 2, "Unexpected per-attempt response")
    if "UNSTABLE" in flags:
        require("ok" in statuses, "Two refusals are stable")
    if deny:
        require(("ok" in statuses) == ("DENIAL_NOT_ENFORCED" in flags), "Refusal and attempt disagree")
    else:
        require(("denied" in statuses) == ("UNEXPECTED_DENIAL" in flags), "Denial and attempt disagree")
        if "ok" not in statuses:
            require(
                not flags.intersection({"EXTRA_FIELDS", "VALUE_MISMATCH"}), "Missing successful response"
            )
