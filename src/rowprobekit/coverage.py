"""Explicit case-to-grant traceability. Never guess coverage from response field names."""

from __future__ import annotations

from .scope import DIMENSIONS, MAX_ROWS, normalize_grants
from .spec import Obj, canonical, keys, require, valid_id

FORMAT = "rowprobekit/coverage-v1"


def _key(grant: Obj) -> tuple[str, ...]:
    return tuple(grant[k] for k in DIMENSIONS)


def normalize_coverage(profile: Obj, lock: Obj, behavior: Obj) -> Obj:
    """Link each case to at least one exact approved grant on that same tool.

    This is a test author's declaration of intent, never runtime proof that
    the service consulted an authorization system. Several tests may address
    the same grant and one test may address multiple fields.
    """
    canonical(profile)
    keys(profile, {"format", "mode", "contract_sha256", "links"})
    require(
        profile["format"] == FORMAT and profile["contract_sha256"] == lock["contract_sha256"],
        "Coverage needs the same contract as the approval",
    )
    require(profile["mode"] in ("report", "require"), "Use report or require for coverage")
    cases = {c["id"]: c["tool"] for c in behavior["cases"]}
    grants = {t["id"]: {_key(g) for g in t["grants"]} for t in lock["tools"]}
    links = profile["links"]
    require(type(links) is list and len(links) == len(cases), "Map each case exactly once")
    normalized = {}
    total = 0
    for link in links:
        keys(link, {"case", "tool", "grants"})
        case, tool = link["case"], link["tool"]
        require(
            valid_id(case) and valid_id(tool) and cases.get(case) == tool and case not in normalized,
            "Coverage case or tool mismatch",
        )
        rows = normalize_grants(link["grants"])
        total += len(rows)
        require(total <= MAX_ROWS and bool(rows), "Map at least one grant per case, up to 4096 links total")
        require(all(_key(row) in grants[tool] for row in rows), "Mapping references an unapproved grant")
        normalized[case] = {"case": case, "tool": tool, "grants": rows}
    return {**profile, "links": [normalized[c] for c in sorted(normalized)]}


def coverage_counts(lock: Obj, behavior: Obj, current: dict[str, Obj]) -> dict[str, Obj]:
    if "coverage" not in lock:
        return {}
    plan = normalize_coverage(lock["coverage"], lock, behavior)
    require(plan == lock["coverage"], "Expected normalized coverage order")
    linked = {t["id"]: set() for t in lock["tools"]}
    passing = {t["id"]: set() for t in lock["tools"]}
    cases = {c["id"]: c["gate"] for c in behavior["cases"]}
    for link in plan["links"]:
        tool = link["tool"]
        rows = {_key(g) for g in link["grants"]}
        linked[tool].update(rows)
        if cases[link["case"]] == "pass":
            passing[tool].update(rows)
    result = {}
    for tool in lock["tools"]:
        name = tool["id"]
        active = {_key(g) for g in current[name]["grants"]} if name in current else set()
        result[name] = {
            "linked": len(linked[name]),
            "unlinked": len(tool["grants"]) - len(linked[name]),
            "passing": len(active & passing[name]),
        }
    return result
