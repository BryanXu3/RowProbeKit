"""Bounded schedules for local, read-only, per-call expectations."""

from __future__ import annotations

from itertools import product

from .spec import Obj, canonical, keys, require, sources, valid_id, validate_observation

PLAN = "rowprobekit/history-plan-v1"
LOG = "rowprobekit/history-log-v1"
REPORT = "rowprobekit/history-report-v1"
MAX_STEPS = 32
MAX_LENGTH = 8
MAX_PATHS = 2048
MAX_CALLS = 6144
MAX_PLAN_BYTES = 256 * 1024
PathIds = tuple[str, ...]


def _budget(count: int, calls: int) -> None:
    require(
        count <= MAX_PATHS and calls <= MAX_CALLS,
        "History budget exceeded (2048 paths or 6144 calls per pass). Select shorter or explicit paths",
    )


def check_paths(ids: tuple[str, ...], paths: list[list[str]]) -> tuple[PathIds, ...]:
    """All and only the ordered cold controls first, then distinct named paths."""
    require(type(paths) is list and len(paths) >= len(ids), "Missing cold controls")
    known = set(ids)
    seen = set()
    result = []
    calls = 0
    for i, path in enumerate(paths):
        require(type(path) is list and 1 <= len(path) <= MAX_LENGTH, "Invalid sequence length")
        if i < len(ids):
            require(path == [ids[i]], "Cold controls must match step order")
        else:
            require(len(path) >= 2, "Each explicit path must have at least two calls")
        require(all(type(x) is str and x in known for x in path), "Unknown step")
        key = tuple(path)
        require(key not in seen, "Duplicate sequence")
        seen.add(key)
        result.append(key)
        calls += len(path)
        _budget(i + 1, calls)
    return tuple(result)


def schedule(plan: Obj) -> tuple[PathIds, ...]:
    keys(plan, {"format", "name", "steps"}, {"paths", "depth"})
    require(plan["format"] == PLAN and valid_id(plan["name"]), "Invalid history plan name or format")
    require(("paths" in plan) != ("depth" in plan), "Choose either paths or depth")
    steps = plan["steps"]
    require(type(steps) is list and 1 <= len(steps) <= MAX_STEPS, "Expected 1 to 32 steps")
    requests = set()
    ids = []
    for step in steps:
        keys(step, {"id", "request"}, {"expect", "sources", "deny"})
        require(valid_id(step["id"]) and step["id"] not in ids, "Invalid or duplicate step id")
        ids.append(step["id"])
        require(type(step["request"]) is dict, "Request must be an object")
        request = canonical(step["request"])
        require(request not in requests, "Each step needs a distinct request context")
        requests.add(request)
        if "deny" in step:
            require(
                step["deny"] is True and "expect" not in step and "sources" not in step,
                "Denied step requires deny=true and no reply or origin",
            )
        else:
            require(type(step.get("expect")) is dict, "Expected an independent response object")
            if "sources" in step:
                sources(step["sources"], allow_empty=False)
    if "paths" in plan:
        paths = plan["paths"]
        require(type(paths) is list, "Expected a list of paths")
        return check_paths(tuple(ids), [[x] for x in ids] + paths)
    depth = plan["depth"]
    require(type(depth) is int and 1 <= depth <= MAX_LENGTH, "Depth must be an integer from 1 to 8")
    lengths = range(1, depth + 1)
    _budget(sum(len(ids) ** n for n in lengths), sum(n * len(ids) ** n for n in lengths))
    return tuple(word for n in lengths for word in product(ids, repeat=n))


def observation(event: Obj) -> None:
    validate_observation(event)
    require(
        "fetch" not in event and ("sources" not in event or event["status"] == "ok"),
        "History accepts only logical origins of successful reads",
    )
