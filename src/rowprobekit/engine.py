"""Evaluate observed responses against a frozen contract, never a majority vote."""

from __future__ import annotations

from collections.abc import Iterable

from .fetches import assess, project
from .spec import (
    ATTEMPTS,
    BASE,
    FETCH_REPORT,
    OBSERVED_REPORT,
    REPORT,
    InputError,
    Obj,
    canonical,
    index_run,
    require,
    validate,
    worlds,
)

EXIT = {"pass": 0, "fail": 1, "review": 3}
UNCERTAIN = frozenset({"MISSING_CALL", "UNAVAILABLE", "UNSTABLE", "SOURCE_MISSING"})


def worst(values: Iterable[str]) -> str:
    statuses = set(values)
    if "fail" in statuses:
        return "fail"
    return "review" if "review" in statuses else "pass"


def _stable(rows: list[Obj]) -> Obj | None:
    """Use only observable business outputs here. Evaluate row evidence separately."""
    if len(rows) != len(ATTEMPTS) or any(r["status"] == "unavailable" for r in rows):
        return None
    normalized = [{k: v for k, v in r.items() if k not in ("sources", "fetch")} for r in rows]
    return normalized[0] if canonical(normalized[0]) == canonical(normalized[1]) else None


def _extra(actual: object, expected: object) -> bool:
    """Detect an extra key or list entry, even on an incomplete repeat."""
    if type(actual) is dict:
        return type(expected) is not dict or any(
            key not in expected or _extra(value, expected[key]) for key, value in actual.items()
        )
    if type(actual) is list:
        return (
            type(expected) is not list
            or len(actual) > len(expected)
            or any(_extra(a, b) for a, b in zip(actual, expected, strict=False))
        )
    return False


def _relation(base: Obj | None, seen: Obj | None) -> str:
    if not base or not seen or base["status"] != "ok" or seen["status"] != "ok":
        return "unknown"
    return "same" if canonical(base["data"]) == canonical(seen["data"]) else "changed"


def _analyze(
    case: Obj, probe: Obj, rows: list[Obj], anchor: Obj | None, *, slots: list[Obj | None] | None = None
) -> Obj:
    kind = probe["kind"]
    seen = _stable(rows)
    codes: list[str] = []
    observed = "unknown"
    value = "unknown"
    source = "unknown" if "sources" in case and kind != "deny" else "off"
    relation = _relation(anchor, seen) if kind in ("invariant", "responsive") else "none"
    expected = probe.get("expect", case["expect"])
    if len(rows) != len(ATTEMPTS):
        codes.append("MISSING_CALL")
    if any(r["status"] == "unavailable" for r in rows):
        codes.append("UNAVAILABLE")
    if not seen and not codes:
        codes.append("UNSTABLE")

    # A single confirmed disclosure or observed out-of-contract source is
    # actionable even if a repeat is missing. Do not attribute a causal
    # dependency to a nondeterministic or incomplete pair.
    oks = [r for r in rows if r["status"] == "ok"]
    no_rows = probe.get("expect_no_rows") is True
    if kind == "deny":
        if no_rows and slots is None:
            visible = [r for r in rows if r["status"] != "unavailable"]
            source = "unknown"
            if any("sources" not in r for r in visible):
                codes.append("SOURCE_MISSING")
            if any(r.get("sources") for r in visible):
                source = "different"
                codes.append("SOURCE_MISMATCH")
            elif seen and all("sources" in r for r in visible):
                source = "match"
        if oks:
            codes.append("DENIAL_NOT_ENFORCED")
            value = "mismatch"
    else:
        if any(_extra(r["data"], expected) for r in oks):
            codes.append("EXTRA_FIELDS")
        if "sources" in case and slots is None:
            if any("sources" not in r for r in oks):
                codes.append("SOURCE_MISSING")
            if any(set(r["sources"]) != set(case["sources"]) for r in oks if "sources" in r):
                source = "different"
                codes.append("SOURCE_MISMATCH")
            elif seen and oks and all("sources" in r for r in oks):
                source = "match"
        if not seen:
            if any(r["status"] == "denied" for r in rows):
                value = "mismatch"
                codes.append("UNEXPECTED_DENIAL")
            if any(canonical(r["data"]) != canonical(expected) for r in oks):
                value = "mismatch"
                if "EXTRA_FIELDS" not in codes:
                    codes.append("VALUE_MISMATCH")
    if seen:
        observed = seen["status"]
        if kind == "deny":
            value = "match" if observed == "denied" else "mismatch"
        elif observed == "denied":
            source = "off"
            value = "mismatch"
            codes.append("UNEXPECTED_DENIAL")
        else:
            actual = seen["data"]
            exact = canonical(actual) == canonical(expected)
            value = "match" if exact else "mismatch"
            if _extra(expected, actual):
                codes.append("MISSING_FIELDS")
            if not exact:
                if kind == "invariant" and relation == "changed":
                    codes.append("INVARIANT_CHANGED")
                elif kind == "responsive" and relation == "same":
                    codes.append("RESPONSIVE_STUCK")
                elif "EXTRA_FIELDS" not in codes and "MISSING_FIELDS" not in codes:
                    codes.append("VALUE_MISMATCH")
    if slots is not None:
        source, selected = assess(slots, 0 if kind == "deny" else len(case["sources"]))
        codes.extend(selected)
    verdict = worst("review" if code in UNCERTAIN else "fail" for code in codes)
    return {
        "id": probe["id"],
        "kind": kind,
        **({"expect_no_rows": True} if no_rows else {}),
        "calls": len(rows),
        **({"fetches": slots} if slots is not None else {}),
        "status": observed,
        "value": value,
        "source": source,
        "relation": relation,
        "verdict": verdict,
        "codes": codes,
    }


def _side(case: Obj, index: dict) -> tuple[Obj, dict[str, Obj | None]]:
    contexts = {}
    for probe in worlds(case):
        keys = [(case["id"], probe["id"], a) for a in ATTEMPTS]
        contexts[probe["id"]] = [index[k] for k in keys if k in index]
    stable = {pid: _stable(rows) for pid, rows in contexts.items()}
    checks = []
    tracked = case.get("track_fetches")
    expected = set(case.get("sources", []))
    for probe in worlds(case):
        slots = None
        if tracked:
            allowed = set() if probe["kind"] == "deny" else expected
            slots = [project(index.get((case["id"], probe["id"], a)), allowed) for a in ATTEMPTS]
        checks.append(_analyze(case, probe, contexts[probe["id"]], stable[BASE], slots=slots))
    return {
        "incomplete": any(code in UNCERTAIN for p in checks for code in p["codes"]),
        "verdict": worst(p["verdict"] for p in checks),
        "worlds": checks,
        "findings": [{"probe": p["id"], "code": c} for p in checks for c in p["codes"]],
    }, stable


def _change(left: str, right: str) -> str:
    if "review" in (left, right):
        return "unresolved"
    if left == "pass":
        return "stable" if right == "pass" else "regression"
    return "fixed" if right == "pass" else "persistent"


def decision(old: Obj, new: Obj) -> tuple[str, str]:
    """Keep coverage of both builds separate from the candidate's release decision."""
    transition = (
        "unresolved" if old["incomplete"] or new["incomplete"] else _change(old["verdict"], new["verdict"])
    )
    return transition, worst((new["verdict"], "review" if old["incomplete"] else "pass"))


def _delta(a: Obj | None, b: Obj | None) -> str:
    if a is None or b is None:
        return "unknown"
    if a["status"] != b["status"]:
        return "changed"
    if a["status"] == "denied":
        return "same"
    return _relation(a, b)


def evidence_counts(cases: list[Obj], side: str) -> Obj:
    """Count per condition, not per call. Correct outputs can have wrong sources."""
    counts = {k: {"match": 0, "mismatch": 0, "unknown": 0} for k in ("eligible", "denials", "rows")}
    for case in cases:
        for check in case[side]["worlds"]:
            expected_denial = check["kind"] == "deny"
            value = check["value"]
            counts["denials" if expected_denial else "eligible"][value] += 1
            no_rows = check.get("expect_no_rows") is True
            if no_rows or case["requires_sources"] and not expected_denial:
                state = {"different": "mismatch", "match": "match"}.get(check["source"], "unknown")
                if no_rows:
                    counts.setdefault("refusal_rows", {"match": 0, "mismatch": 0, "unknown": 0})[state] += 1
                else:
                    counts["rows"][state] += 1
    return counts


def compare(contract: Obj, before: Obj, after: Obj) -> Obj:
    """Return a value-free report. A bad baseline cannot bless a bad candidate."""
    try:
        digest = validate(contract)
    except InputError as error:
        raise InputError(f"contract: {error}") from None

    def index(label, data):
        try:
            return index_run(contract, digest, data)
        except InputError as error:
            raise InputError(f"{label}: {error}") from None

    left = index("before", before)
    right = index("after", after)
    require(before["build"] != after["build"], "Build names must differ")
    cases = []
    for case in contract["cases"]:
        old, first = _side(case, left)
        new, second = _side(case, right)
        transition, gate = decision(old, new)
        cases.append(
            {
                "id": case["id"],
                "tool": case["tool"],
                "requires_sources": "sources" in case,
                **({"expected_rows": len(case["sources"])} if case.get("track_fetches") else {}),
                "before": old,
                "after": new,
                "transition": transition,
                "gate": gate,
                "output_delta": {pid: _delta(first[pid], second[pid]) for pid in first},
            }
        )
    version = REPORT
    if any("expected_rows" in c for c in cases):
        version = FETCH_REPORT
    elif any(w.get("expect_no_rows") for c in cases for w in c["before"]["worlds"]):
        version = OBSERVED_REPORT
    return {
        "format": version,
        "suite": contract["name"],
        "contract_sha256": digest,
        "before": before["build"],
        "after": after["build"],
        "verdict": worst(c["gate"] for c in cases),
        "summary": {
            "evidence": {side: evidence_counts(cases, side) for side in ("before", "after")},
            "cases": len(cases),
            "baseline_calls": len(left),
            "candidate_calls": len(right),
            "expected_calls_per_build": len(ATTEMPTS) * sum(len(c["output_delta"]) for c in cases),
            "transitions": {
                t: sum(c["transition"] == t for c in cases)
                for t in ("stable", "regression", "persistent", "fixed", "unresolved")
            },
            "candidate": {
                t: sum(c["after"]["verdict"] == t for c in cases) for t in ("pass", "fail", "review")
            },
        },
        "cases": cases,
    }
