"""Review a read-only tool release against a separately retained approval.

A pin is a checksum of the accepted inputs. Store it in a protected location.
Neither a pin nor an imported review authenticates its producer.
"""

from __future__ import annotations

import hashlib
import re
from copy import deepcopy

from .coverage import coverage_counts, normalize_coverage
from .engine import compare, worst
from .scope import MAX_ROWS, diff_grants, normalize_grants
from .spec import Obj, canonical, keys, require, valid_id, validate
from .wire import validate_report

SURFACE = "rowprobekit/surface-v1"
APPROVAL = "rowprobekit/approval-v1"
REVIEW = "rowprobekit/review-v1"
PARTS = ("identity", "description", "input", "output", "hints", "other")
_GROUP = {
    "name": "identity",
    "title": "description",
    "description": "description",
    "icons": "description",
    "inputSchema": "input",
    "input_schema": "input",
    "outputSchema": "output",
    "output_schema": "output",
    "annotations": "hints",
}
_MAX_TOOLS = 256


def fingerprint(value: object) -> str:
    """Canonical UTF-8 JSON SHA-256. File whitespace and object key order do not matter."""
    return hashlib.sha256(canonical(value)).hexdigest()


def _digest(value: object) -> None:
    require(
        type(value) is str and re.fullmatch(r"[a-f0-9]{64}", value) is not None,
        "Expected lowercase SHA-256",
    )


def _definition(definition: Obj) -> Obj:
    require(type(definition) is dict and bool(definition), "Provide a complete, nonempty tool definition")
    groups: Obj = {k: {} for k in PARTS}
    for key, value in definition.items():
        groups[_GROUP.get(key, "other")][key] = value
    return {part: fingerprint(group) for part, group in groups.items()}


def _tools(tools: list[Obj], *, sealed: bool, baseline: bool) -> list[Obj]:
    require(type(tools) is list and len(tools) <= _MAX_TOOLS, "Expected up to 256 tools")
    out: dict[str, Obj] = {}
    count = 0
    for item in tools:
        keys(item, {"id", "definition", "grants"})
        name = item["id"]
        require(valid_id(name) and name not in out, "Invalid or duplicate tool alias")
        grants = normalize_grants(item["grants"])
        count += len(grants)
        require(count <= MAX_ROWS, "Supply at most 4096 grants per build")
        require(grants or not baseline, "Each approved tool needs at least one exact grant")
        definition = item["definition"]
        if sealed:
            keys(definition, set(PARTS))
            for value in definition.values():
                _digest(value)
        else:
            definition = _definition(definition)
        out[name] = {"id": name, "definition": dict(definition), "grants": grants}
    result = [out[k] for k in sorted(out)]
    if sealed:
        require(tools == result, "Expected normalized tool and grant order")
    return result


def _snapshot(capture: Obj, surface: Obj, *, baseline: bool) -> Obj:
    canonical(surface)
    keys(surface, {"format", "build", "tools"})
    require(
        surface["format"] == SURFACE and surface["build"] == capture["build"],
        "Surface format or capture build mismatch",
    )
    return {
        "build": capture["build"],
        "capture_sha256": fingerprint(capture),
        "tools": _tools(surface["tools"], sealed=False, baseline=baseline),
    }


def _approved_cases(behavior: Obj, tools: list[Obj]) -> None:
    cases = behavior["cases"]
    require(
        {c["tool"] for c in cases} == {t["id"] for t in tools},
        "Cover every approved tool and only approved tools in the contract",
    )
    for c in cases:
        require(
            c["requires_sources"] and any(w["kind"] == "deny" for w in c["before"]["worlds"]),
            "Release checks need row evidence and a denial probe for every case",
        )
        require(c["before"]["verdict"] == "pass", "The accepted build must pass all baseline checks")


def pin(contract: Obj, baseline: Obj, surface: Obj, *, coverage: Obj | None = None) -> Obj:
    """Freeze a tested baseline and a manually approved, exact grant inventory.

    Use an ordered, bound fixture. Every case must observe row identities and
    test a business denial. This deliberately stricter profile leaves plain
    compare() available for applications without either observation.
    Each tool in surface["tools"] provides id, definition and grants. Use
    exact public aliases for role, system, feature, field, action and region.
    An optional coverage-v1 file links positive tests to specific approved grants.
    Mode require holds a release for review if an approved grant is unlinked.
    """
    require(type(contract) is dict and "fixture_sha256" in contract, "Bind the fixture before pinning")
    digest = validate(contract)
    require(type(baseline) is dict, "Expected a baseline capture")
    # compare() already owns baseline semantics. Avoid an independent evaluator.
    check_name = "pin-check" if baseline.get("build") != "pin-check" else "repeat"
    behavior = compare(contract, baseline, {**baseline, "build": check_name})
    snapshot = _snapshot(baseline, surface, baseline=True)
    _approved_cases(behavior, snapshot["tools"])
    lock = {"format": APPROVAL, "suite": contract["name"], "contract_sha256": digest, **snapshot}
    if coverage is not None:
        lock["coverage"] = normalize_coverage(coverage, lock, behavior)
    canonical(lock)
    return lock


def _validate_lock(lock: Obj) -> None:
    canonical(lock)
    keys(lock, {"format", "suite", "contract_sha256", "build", "capture_sha256", "tools"}, {"coverage"})
    require(
        lock["format"] == APPROVAL and valid_id(lock["suite"]) and valid_id(lock["build"]),
        "Invalid approval file",
    )
    _digest(lock["capture_sha256"])
    _digest(lock["contract_sha256"])
    _tools(lock["tools"], sealed=True, baseline=True)


def _summarize(lock: Obj, candidate: Obj, behavior: Obj) -> Obj:
    prior = {item["id"]: item for item in lock["tools"]}
    next_tools = {item["id"]: item for item in candidate["tools"]}
    links = coverage_counts(lock, behavior, next_tools)
    cases: dict[str, list[str]] = {}
    for case in behavior["cases"]:
        cases.setdefault(case["tool"], []).append(case["gate"])
    results = []
    for name in sorted(set(prior) | set(next_tools)):
        left, right = prior.get(name), next_tools.get(name)
        access = diff_grants(left["grants"] if left else [], right["grants"] if right else [])
        checks = worst(cases[name]) if name in cases else "untested"
        changes = []
        codes = []
        if left is None:
            codes.append("NEW_TOOL")
        elif right is None:
            codes.append("TOOL_ABSENT")
        else:
            changes = [key for key in PARTS if left["definition"][key] != right["definition"][key]]
            if changes:
                codes.append("DEFINITION_CHANGED")
        if access["added"]:
            codes.append("GRANT_ADDED")
        if access["removed"]:
            codes.append("GRANT_REMOVED")
        if name in links and links[name]["unlinked"] and lock["coverage"]["mode"] == "require":
            codes.append("GRANT_UNTESTED")
        if checks == "fail":
            codes.append("BEHAVIOR_FAILED")
        if any(c["after"]["incomplete"] for c in behavior["cases"] if c["tool"] == name):
            codes.append("EVIDENCE_INCOMPLETE")
        status = worst(
            "fail" if code in ("NEW_TOOL", "GRANT_ADDED", "BEHAVIOR_FAILED") else "review" for code in codes
        )
        results.append(
            {
                "id": name,
                "changed": changes,
                "grants": {
                    key: len(value) if type(value) is list else value
                    for key, value in access.items()
                    if key not in ("format", "verdict")
                },
                **({"coverage": links[name]} if name in links else {}),
                "behavior": checks,
                "codes": codes,
                "verdict": status,
            }
        )
    return {
        "format": REVIEW,
        "approval": lock,
        "approval_sha256": fingerprint(lock),
        "candidate": candidate,
        "behavior": behavior,
        "tools": results,
        "verdict": worst(item["verdict"] for item in results),
    }


def review(
    contract: Obj,
    baseline: Obj,
    candidate: Obj,
    approval: Obj,
    surface: Obj,
    *,
    expected_lock: str | None = None,
) -> Obj:
    """Compare two captures, the approved lock and the candidate's current surface.

    In CI, provide expected_lock from outside the candidate's control. Supplying
    a matching checksum establishes input consistency, not actor identity.
    """
    _validate_lock(approval)
    require(type(baseline) is dict, "Expected a baseline capture")
    if expected_lock is not None:
        _digest(expected_lock)
        require(
            fingerprint(approval) == expected_lock, "Approval fingerprint differs from the trusted value"
        )
    digest = validate(contract)
    require(
        "fixture_sha256" in contract
        and digest == approval["contract_sha256"]
        and contract["name"] == approval["suite"],
        "Approval does not match this bound contract",
    )
    require(
        fingerprint(baseline) == approval["capture_sha256"] and baseline.get("build") == approval["build"],
        "Approval does not match the retained baseline capture",
    )
    behavior = compare(contract, baseline, candidate)
    _approved_cases(behavior, approval["tools"])
    snapshot = _snapshot(candidate, surface, baseline=False)
    result = _summarize(deepcopy(approval), snapshot, behavior)
    canonical(result)
    return result


def validate_review(receipt: Obj) -> None:
    """Check internal consistency for presentation. Raw captures are unavailable here."""
    raw = canonical(receipt)
    keys(receipt, {"format", "approval", "approval_sha256", "candidate", "behavior", "tools", "verdict"})
    require(receipt["format"] == REVIEW, "Expected a release review")
    lock, current, behavior = receipt["approval"], receipt["candidate"], receipt["behavior"]
    _validate_lock(lock)
    keys(current, {"build", "capture_sha256", "tools"})
    _digest(current["capture_sha256"])
    _tools(current["tools"], sealed=True, baseline=False)
    validate_report(behavior)
    require(
        lock["suite"] == behavior["suite"]
        and lock["contract_sha256"] == behavior["contract_sha256"]
        and lock["build"] == behavior["before"]
        and current["build"] == behavior["after"]
        and lock["capture_sha256"] != current["capture_sha256"],
        "Review and behavior evidence do not agree",
    )
    _approved_cases(behavior, lock["tools"])
    require(raw == canonical(_summarize(lock, current, behavior)), "Inconsistent release review")
