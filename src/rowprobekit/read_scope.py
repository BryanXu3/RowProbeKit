"""Check two observed reads against a minimum and maximum set of row aliases."""

from __future__ import annotations

from .spec import ATTEMPTS, MAX_FETCHES, Obj, require, valid_id, validate_observation


def _aliases(values: list[str]) -> set[str]:
    require(type(values) is list and len(values) <= MAX_FETCHES, "Expected a bounded list of row aliases")
    require(all(valid_id(value) for value in values), "Invalid row alias")
    aliases = set(values)
    require(len(aliases) == len(values), "Duplicate row alias")
    return aliases


def _counts(attempt: Obj | None, required: set[str], allowed: set[str]) -> Obj | None:
    if attempt is None:
        return None
    require(type(attempt) is dict and all(type(k) is str for k in attempt), "Invalid read attempt")
    require(type(attempt.get("status")) is str, "Invalid read status")
    require("sources" not in attempt, "Use observed() for read evidence")
    log = attempt.get("fetch")
    if log is not None:
        require(
            type(log) is dict
            and all(type(k) is str for k in log)
            and type(log.get("keys")) is list
            and len(log["keys"]) <= MAX_FETCHES,
            "Invalid fetch log",
        )
    validate_observation(attempt)
    summary = {"status": attempt["status"]}
    if log is not None:
        labels = set(log["keys"])
        matched = len(labels & required)
        other = len(labels - allowed)
        summary.update(
            count=log["count"],
            unknown=log["unknown"],
            matched=matched,
            optional=len(labels) - matched - other,
            other=other,
            complete=log["complete"],
        )
    return summary


def check_read_scope(
    attempts: list[Obj | None], *, required: list[str], allowed: list[str] | None = None, deny: bool = False
) -> Obj:
    """Check two attempts independently at a trusted row observation boundary.

    Each slot holds observed(ok(data), rows), an observed denial or timeout,
    a bare result when there was no observer, or None for a missing call.
    Each successful read must include every required alias and stay within
    allowed (default: required). Use unique aliases in both lists. A denial
    policy requires empty lists, explicit refusals and zero fetched rows.

    A proven violation on either attempt yields fail, even with incomplete
    evidence elsewhere. Gaps alone yield review. Only two fully observed,
    compliant attempts pass. The check ignores payload contents, row order
    and repeat counts. Invalid input raises InputError without echoing it.

    The report preserves slot order. None means no call, status alone means
    no observer. count and unknown count row occurrences. matched, optional
    and other count distinct known aliases inside the required set, in the
    remaining allowed set and outside the allowed set, respectively.
    """
    require(type(attempts) is list and len(attempts) == len(ATTEMPTS), "Expected two read attempts")
    require(type(deny) is bool, "Specify deny as a boolean")
    needed = _aliases(required)
    visible = needed if allowed is None else _aliases(allowed)
    require(needed <= visible, "Required rows must be allowed")
    require(not deny or not visible, "Denials require empty row sets")
    slots = [_counts(attempt, needed, visible) for attempt in attempts]
    failures, gaps = set(), set()
    for slot in slots:
        if slot is None:
            gaps.add("MISSING_CALL")
            continue
        status = slot["status"]
        if status == "unavailable":
            gaps.add("UNAVAILABLE")
        elif deny and status == "ok":
            failures.add("DENIAL_NOT_ENFORCED")
        elif not deny and status == "denied":
            failures.add("UNEXPECTED_DENIAL")
        if "count" not in slot:
            gaps.add("FETCH_MISSING")
            continue
        if not slot["complete"]:
            gaps.add("FETCH_INCOMPLETE")
        if slot["unknown"]:
            gaps.add("UNKNOWN_ROW")
        if slot["other"] or (not visible and slot["count"]):
            failures.add("OUT_OF_SCOPE")
        # Each unidentified occurrence could cover at most one missing alias.
        if status == "ok" and slot["complete"] and slot["matched"] + slot["unknown"] < len(needed):
            failures.add("REQUIRED_MISSING")
    return {
        "format": "rowprobekit/read-scope-v1",
        "verdict": "fail" if failures else "review" if gaps else "pass",
        "codes": sorted(failures | gaps),
        "deny": deny,
        "required": len(needed),
        "allowed": len(visible),
        "attempts": slots,
    }
