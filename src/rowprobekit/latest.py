"""Check a successful latest-record lookup against a trusted, ordered scope."""

from .spec import Obj, canonical, require, valid_id


def check_latest(*, visible: list[str] | None, source: str | None, expected: object, reply: object) -> Obj:
    """Compare a returned value and the record used to produce it.

    Pass the complete list of currently visible record aliases, newest first,
    from an independent fixture. An empty list forbids every successful result.
    Use None for an unknown scope or a missing source. The source must come
    from the actual writer or cache entry. Replies are type-strict JSON values.
    Check refusals separately. Reports omit all inputs.
    """
    require(source is None or valid_id(source), "Expected an observed record alias or None")
    if visible is not None:
        require(
            type(visible) is list and len(visible) <= 65536 and all(valid_id(k) for k in visible),
            "Expected up to 65536 visible record aliases or None",
        )
        require(len(set(visible)) == len(visible), "Visible aliases must be unique")

    matches = canonical(expected) == canonical(reply)
    if visible is not None and not visible:
        origin = "outside"
    elif visible is None or source is None:
        origin = "unknown"
    elif source == visible[0]:
        origin = "current"
    elif source in visible:
        origin = "stale"
    else:
        origin = "outside"
    if not matches or origin in ("outside", "stale"):
        verdict = "fail"
    else:
        verdict = "review" if origin == "unknown" else "pass"
    return {"verdict": verdict, "reply": "match" if matches else "different", "source": origin}
