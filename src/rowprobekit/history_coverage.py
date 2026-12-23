"""Account for specific prefixes from a fresh instance, without running handlers.

These are six common questions a reviewer can ask, not a model of all possible
state transitions. A prefix may have been fully observed and still have failed.
"""

from __future__ import annotations

from collections.abc import Iterator

from .history import HistoryTrial
from .history_report import SIDES, _uncertain, validate_history
from .history_spec import MAX_CALLS, MAX_PATHS, MAX_PLAN_BYTES, REPORT, PathIds
from .spec import Obj, canonical, require

FAMILIES = ("reuse", "switch", "repeat", "return", "revoke", "restore")


def _patterns(steps: list[Obj], vary: str | None) -> Iterator[tuple[str, PathIds]]:
    """Keep source order. Requests have already passed the uniqueness check."""
    groups = {}
    reads = {}
    for step in steps:
        alias = step["id"]
        reads[alias] = step.get("kind") == "read" if "kind" in step else not step.get("deny")
        if vary is not None:
            request = step["request"]
            require(
                type(vary) is str and bool(vary) and vary in request,
                "Select one top-level field present in every request",
            )
            # Distinct requests with equal complements must differ at 'vary'.
            groups[alias] = canonical({k: v for k, v in request.items() if k != vary})
    for a, readable in reads.items():
        for b, other in reads.items():
            if vary is not None and (a == b or groups[a] != groups[b]):
                continue
            if readable and other:
                if a == b:
                    yield "reuse", (a, a)
                else:
                    yield "switch", (a, b)
                    yield "repeat", (a, a, b)
                    yield "return", (a, b, a)
            elif readable:
                yield "revoke", (a, b)
            elif other:
                yield "restore", (a, b)


def _starts(paths) -> set[PathIds]:
    return {tuple(p[:n]) for p in paths for n in (2, 3) if len(p) >= n}


def _measured(report: Obj) -> set[PathIds]:
    observed = set()
    for item in report["paths"]:
        for n in (2, 3):
            if n <= len(item["path"]) and not any(
                _uncertain(c) for side in SIDES for row in item[side] for c in row[:n]
            ):
                observed.add(tuple(item["path"][:n]))
    return observed


def history_coverage(document: HistoryTrial | Obj, *, vary: str | None = None) -> Obj:
    """Summarize scheduled and fully observed prefixes. Return public aliases only.

    'vary' narrows a private plan to pairs differing in just that request field.
    On a report, observed requires a single path with complete evidence for
    the whole prefix on both attempts in both builds. A plan has no observation.
    """
    report = type(document) is dict and document.get("format") == REPORT
    if report:
        validate_history(document)
        require(vary is None, "Use the private plan to select a request field")
        steps = document["steps"]
        digest = document["plan_sha256"]
        suite = document["suite"]
        paths = [item["path"] for item in document["paths"]]
        observed = _measured(document)
    else:
        trial = document if isinstance(document, HistoryTrial) else HistoryTrial(document)
        plan = trial.plan
        steps = plan["steps"]
        digest = trial.digest
        suite = plan["name"]
        paths = trial.paths
    scheduled = _starts(paths)
    families = {
        name: {
            "total": 0,
            "scheduled": 0,
            "observed": 0 if report else None,
            "missing": None,
            "uncertain": None,
        }
        for name in FAMILIES
    }
    for name, path in _patterns(steps, vary):
        group = families[name]
        group["total"] += 1
        if path not in scheduled:
            if group["missing"] is None:
                group["missing"] = list(path)
            continue
        group["scheduled"] += 1
        if report:
            if path in observed:
                group["observed"] += 1
            elif group["uncertain"] is None:
                group["uncertain"] = list(path)
    return {
        "format": "rowprobekit/history-coverage-v1",
        "suite": suite,
        "plan_sha256": digest,
        "from_report": report,
        "restricted": vary is not None,
        "calls_per_pass": sum(map(len, paths)),
        "families": families,
    }


def extend_history(
    trial: HistoryTrial, *, family: str, budget: int, vary: str | None = None
) -> HistoryTrial:
    """Append missing prefixes from one family, in step order, within the limits.

    Budget is additional handler calls per pass of one build. Extend only the
    schedule, never observations. Re-run both builds with the returned trial.
    """
    require(isinstance(trial, HistoryTrial), "Expected a HistoryTrial")
    require(type(family) is str and family in FAMILIES, "Unknown prefix family")
    require(type(budget) is int and 0 <= budget <= MAX_CALLS, "Use a budget of 0 to 6144 calls per pass")
    plan = trial.plan
    present = _starts(trial.paths)
    # Expanding 'depth' explicitly can itself exceed the private plan byte limit.
    plan.pop("depth", None)
    paths = plan["paths"] = [list(p) for p in trial.paths if len(p) > 1]
    count = len(trial.paths)
    left = min(budget, MAX_CALLS - trial.calls_per_pass)
    length = len(canonical(plan))
    for name, path in _patterns(plan["steps"], vary):
        if name != family or path in present:
            continue
        need = len(canonical(list(path))) + bool(paths)
        if count == MAX_PATHS or len(path) > left or length + need > MAX_PLAN_BYTES:
            break
        paths.append(list(path))
        count += 1
        length += need
        left -= len(path)
    return HistoryTrial(plan) if count > len(trial.paths) else trial
