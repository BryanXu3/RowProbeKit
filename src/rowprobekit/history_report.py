"""Redacted history verdicts, receipt validation and shortest observed prefixes."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from .engine import _extra, worst
from .history_spec import MAX_STEPS, REPORT, PathIds, check_paths
from .spec import ATTEMPTS, Obj, canonical, keys, require, valid_id

SIDES = ("before", "after")
GATES = ("pass", "fail", "review")
READ = ("match", "different", "extra", "missing_fields", "fields_changed")
UNKNOWN = ("unavailable", "missing_call", "skipped")
ORIGINS = ("match", "different", "missing")


def _reply(actual: Obj, expected: Obj) -> str:
    if canonical(actual) == canonical(expected):
        return "match"
    extra, missing = _extra(actual, expected), _extra(expected, actual)
    if extra and missing:
        return "fields_changed"
    if extra:
        return "extra"
    return "missing_fields" if missing else "different"


def _cell(step: Obj, actual: Obj | None, outputs_only: bool) -> Obj:
    origin = "off"
    if actual is None:
        reply = "missing_call"
    elif actual["status"] == "unavailable":
        reply = "unavailable"
    elif actual["status"] == "denied":
        reply = "denied" if step.get("deny") else "unexpected_denial"
    elif step.get("deny"):
        reply = "unexpected_reply"
    else:
        reply = _reply(actual["data"], step["expect"])
        if not outputs_only and "sources" in step:
            if "sources" not in actual:
                origin = "missing"
            else:
                origin = "match" if set(step["sources"]) == set(actual["sources"]) else "different"
    return {"reply": reply, "origin": origin}


def cell_status(cell: Obj) -> str:
    """One definite discrepancy outweighs incomplete information."""
    if cell["reply"] in UNKNOWN:
        return "review"
    if cell["reply"] not in ("match", "denied") or cell["origin"] == "different":
        return "fail"
    return "review" if cell["origin"] == "missing" else "pass"


def _uncertain(cell: Obj) -> bool:
    return cell["reply"] in UNKNOWN or cell["origin"] == "missing"


def path_status(path: Obj, side: str) -> str:
    return worst(cell_status(c) for row in path[side] for c in row)


def _gate(path: Obj) -> str:
    # A known broken reference can be fixed. A missing reference comparison
    # cannot certify a clean release even when the candidate itself passes.
    status = path_status(path, "after")
    if status == "pass" and any(_uncertain(c) for row in path["before"] for c in row):
        return "review"
    return status


def _summary(paths: list[Obj]) -> Obj:
    out: Obj = {"paths": len(paths), "scheduled": sum(len(p["path"]) for p in paths) * len(ATTEMPTS)}
    for side in SIDES:
        cold: Counter[str] = Counter()
        total: Counter[str] = Counter()
        calls = 0
        for path in paths:
            status = path_status(path, side)
            if len(path["path"]) == 1:
                cold[status] += 1
            total[status] += 1
            calls += sum(c["reply"] not in ("missing_call", "skipped") for row in path[side] for c in row)
        out[side] = {
            "calls": calls,
            "cold": {key: cold[key] for key in GATES},
            "all": {key: total[key] for key in GATES},
        }
    return out


def _row(path: PathIds, steps: dict[str, Obj], results: list[Obj], outputs_only: bool) -> list[Obj]:
    row = []
    stopped = False
    for i, alias in enumerate(path):
        if stopped:
            row.append({"reply": "skipped", "origin": "off"})
            continue
        cell = _cell(steps[alias], results[i] if i < len(results) else None, outputs_only)
        row.append(cell)
        stopped = cell["reply"] in UNKNOWN
    return row


RunIndex = dict[tuple[PathIds, int], list[Obj]]


def build_report(
    plan: Obj,
    digest: str,
    schedule: tuple[PathIds, ...],
    names: tuple[str, str],
    captures: tuple[RunIndex, RunIndex],
    outputs_only: bool,
) -> Obj:
    steps = {step["id"]: step for step in plan["steps"]}
    paths = []
    for path in schedule:
        item: Obj = {"path": list(path)}
        for side, index in zip(SIDES, captures, strict=True):
            item[side] = [
                _row(path, steps, index.get((path, attempt), []), outputs_only) for attempt in ATTEMPTS
            ]
        item["gate"] = _gate(item)
        paths.append(item)
    report = {
        "format": REPORT,
        "suite": plan["name"],
        "plan_sha256": digest,
        "before": names[0],
        "after": names[1],
        "outputs_only": outputs_only,
        "steps": [
            {"id": alias, "kind": "deny" if step.get("deny") else "read", "trace": "sources" in step}
            for alias, step in steps.items()
        ],
        "paths": paths,
        "summary": _summary(paths),
        "verdict": worst(p["gate"] for p in paths),
    }
    canonical(report)
    return report


def _replies(report: Obj) -> Obj:
    """Derive an independent visible-only result from a freshly assessed full report.

    A missing *reference* origin can change the gate. Recompute every gate and both
    summaries, and never share mutable cells with the original report.
    """
    paths = []
    for path in report["paths"]:
        item = {"path": path["path"].copy()}
        for side in SIDES:
            item[side] = [[{"reply": cell["reply"], "origin": "off"} for cell in row] for row in path[side]]
        item["gate"] = _gate(item)
        paths.append(item)
    reply = {
        **report,
        "steps": [step.copy() for step in report["steps"]],
        "outputs_only": True,
        "paths": paths,
        "summary": _summary(paths),
        "verdict": worst(p["gate"] for p in paths),
    }
    canonical(reply)
    return reply


def _validate_row(path: list[str], row: list[Obj], steps: dict[str, Obj], outputs_only: bool) -> None:
    require(type(row) is list and len(row) == len(path), "Incomplete history row")
    stopped = False
    for alias, cell in zip(path, row, strict=True):
        keys(cell, {"reply", "origin"})
        reply, origin = cell["reply"], cell["origin"]
        require((reply == "skipped") == stopped, "Inconsistent skipped history suffix")
        step = steps[alias]
        replies = ("denied", "unexpected_reply") if step["kind"] == "deny" else (*READ, "unexpected_denial")
        require(reply in (*replies, *UNKNOWN), "Invalid history reply")
        traced = not outputs_only and step["trace"] and reply in READ
        require(origin in (ORIGINS if traced else ("off",)), "Inconsistent history origin")
        stopped = reply in UNKNOWN


def validate_history(report: Obj) -> None:
    """Check public receipt invariants. Authenticity needs the private plan and both captures."""
    canonical(report)
    keys(
        report,
        {
            "format",
            "suite",
            "plan_sha256",
            "before",
            "after",
            "outputs_only",
            "steps",
            "paths",
            "summary",
            "verdict",
        },
    )
    require(report["format"] == REPORT, "Expected a history report")
    digest = report["plan_sha256"]
    require(type(digest) is str and bool(re.fullmatch(r"[0-9a-f]{64}", digest)), "Invalid plan digest")
    require(all(valid_id(report[k]) for k in ("suite", *SIDES)), "Invalid public identifier")
    require(report["before"] != report["after"], "Build labels must differ")
    require(type(report["outputs_only"]) is bool, "Invalid reply-only flag")
    labels = report["steps"]
    require(type(labels) is list and 1 <= len(labels) <= MAX_STEPS, "Invalid history steps")
    steps = {}
    for step in labels:
        keys(step, {"id", "kind", "trace"})
        require(valid_id(step["id"]) and step["id"] not in steps, "Invalid or duplicate step label")
        require(step["kind"] in ("read", "deny") and type(step["trace"]) is bool, "Invalid step policy")
        require(not step["trace"] or step["kind"] == "read", "A refusal has no logical read origin")
        steps[step["id"]] = step
    paths = report["paths"]
    require(type(paths) is list, "Invalid history paths")
    for item in paths:
        keys(item, {"path", "before", "after", "gate"})
    check_paths(tuple(steps), [p["path"] for p in paths])
    for item in paths:
        for side in SIDES:
            rows = item[side]
            require(type(rows) is list and len(rows) == len(ATTEMPTS), "Expected two passes")
            for row in rows:
                _validate_row(item["path"], row, steps, report["outputs_only"])
        require(item["gate"] == _gate(item), "Inconsistent path decision")
    require(canonical(report["summary"]) == canonical(_summary(paths)), "Inconsistent history totals")
    require(report["verdict"] == worst(p["gate"] for p in paths), "Inconsistent history decision")


def _findings(report: Obj, side: str, *, gate: str | None = None) -> list[Obj]:
    cold = {p["path"][0]: path_status(p, side) for p in report["paths"] if len(p["path"]) == 1}
    choices: dict[tuple[Any, ...], Obj] = {}
    for i, item in enumerate(report["paths"]):
        if gate is not None and item["gate"] != gate:
            continue
        for attempt, row in enumerate(item[side], start=1):
            for n, cell in enumerate(row, start=1):
                status = cell_status(cell)
                if status == "pass" or cell["reply"] == "skipped":
                    continue
                prefix = tuple(item["path"][:n])
                key = prefix, cell["reply"], cell["origin"]
                choices.setdefault(
                    key,
                    {
                        "path_index": i,
                        "attempt": attempt,
                        "prefix": list(prefix),
                        "status": status,
                        "cold": cold[prefix[-1]],
                        **cell,
                    },
                )
    return sorted(
        choices.values(),
        key=lambda f: (f["status"] != "fail", len(f["prefix"]), f["path_index"], f["attempt"]),
    )


def history_findings(report: Obj, side: str = "after") -> list[Obj]:
    """Flagged prefixes, including missing positions. Only path_index is 0-based."""
    validate_history(report)
    require(side in SIDES, "Unknown report side")
    return _findings(report, side)
