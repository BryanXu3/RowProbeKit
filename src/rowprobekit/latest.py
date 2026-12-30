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


def check_latest_version(
    *,
    visible: list[str] | None,
    source: str | None,
    expected: object,
    reply: object,
    expected_version: int | str | None,
    source_version: int | str | None,
) -> Obj:
    """Require a successful lookup to use the current revision of the latest row.

    Supply the expected version of visible[0] independently of the lookup.
    Bind source_version to the actual writer or cache fill, never to a later
    read of the same primary key. Versions are opaque tokens scoped to one
    alias. A missing token is None. The result omits aliases, tokens and values.

    Use check_latest instead when an identical older edition of the current
    row satisfies the contract. Neither function validates a refusal.
    """
    for token in (expected_version, source_version):
        require(
            token is None or valid_id(token) or (type(token) is int and 0 <= token <= 9007199254740991),
            "Expected a version alias, a nonnegative safe integer or None",
        )
    result = check_latest(visible=visible, source=source, expected=expected, reply=reply)
    if result["source"] in ("outside", "stale"):
        version = "unrelated"
    elif result["source"] != "current" or source_version is None or expected_version is None:
        version = "unknown"
    elif source_version == expected_version:
        version = "match"
    else:
        version = "different"
    if version == "different":
        result["verdict"] = "fail"
    elif version == "unknown" and result["verdict"] == "pass":
        result["verdict"] = "review"
    return {**result, "version": version}
