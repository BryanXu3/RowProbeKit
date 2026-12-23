"""Allow-list of the fields allowed into a release report.

The caller can freely extend a copy of a result in their own program. Passing
that enriched result to the bundled exporter is deliberately unsupported.
"""

import re

from .engine import UNCERTAIN, decision, evidence_counts, worst
from .fetches import validate_slots
from .spec import (
    FETCH_REPORT,
    MAX_FETCHES,
    MAX_WORLDS,
    OBSERVED_REPORT,
    REPORT,
    Obj,
    canonical,
    keys,
    require,
    valid_id,
)

STATES = {"pass", "fail", "review"}
STEPS = {"stable", "persistent", "fixed", "regression", "unresolved"}
CODES = UNCERTAIN | {
    "SOURCE_MISMATCH",
    "VALUE_MISMATCH",
    "EXTRA_FIELDS",
    "MISSING_FIELDS",
    "INVARIANT_CHANGED",
    "RESPONSIVE_STUCK",
    "UNEXPECTED_DENIAL",
    "DENIAL_NOT_ENFORCED",
}


def _select(value, allowed):
    require(type(value) is str and value in allowed, "Unexpected report value")


def _ids(*values):
    require(all(valid_id(v) for v in values), "Invalid public identifier")


def _list(value):
    require(type(value) is list, "Expected report list")
    return value


def _counts(block, fields):
    keys(block, fields)
    require(all(type(n) is int and n >= 0 for n in block.values()), "Expected report counts")


def _check_comparison(a: Obj, b: Obj, change: str) -> None:
    """Compare two known outputs judged against the same expectation."""
    if change == "same":
        fields = {"EXTRA_FIELDS", "MISSING_FIELDS"}
        require(
            a["status"] == b["status"]
            and a["value"] == b["value"]
            and fields.intersection(a["codes"]) == fields.intersection(b["codes"]),
            "Expected output change",
        )
    elif a["status"] == b["status"]:
        require(
            a["status"] == "ok" and not a["value"] == b["value"] == "match",
            "Unexpected output change",
        )


def _check_observation(world: Obj, base: Obj, traced: bool, expected_rows: int | None) -> None:
    """Check what two calls could establish without inferring any raw payloads."""
    codes = set(world["codes"])
    status, kind = world["status"], world["kind"]
    missing = world["calls"] < 2
    unavailable, unstable = "UNAVAILABLE" in codes, "UNSTABLE" in codes
    # UNAVAILABLE marks at least one lost call but does not give an exact count.
    max_visible = world["calls"] - int(unavailable)
    require(max_visible >= 0 and missing == ("MISSING_CALL" in codes), "Inconsistent call count")
    require(not unstable or not (missing or unavailable), "Inconsistent repeat observations")
    unknown = missing or unavailable or unstable
    require(unknown == (status == "unknown"), "Inconsistent response status")

    deny = kind == "deny"
    empty = "expect_no_rows" in world
    if empty:
        require(traced and deny and world["expect_no_rows"] is True, "Invalid refusal evidence rule")
    if expected_rows is not None:
        validate_slots(world, expected_rows)
    else:
        needs = empty or (traced and not deny and status != "denied")
        row_issues = codes & {"SOURCE_MISSING", "SOURCE_MISMATCH"}
        # One observation cannot both omit a trace and report the wrong selection.
        # An ordinary denial supplies no evidence about eligible rows.
        require(not row_issues or needs, "Unexpected row finding")
        require(
            len(row_issues) + int("UNEXPECTED_DENIAL" in codes) <= max_visible, "Inconsistent row findings"
        )
        if not needs:
            source = "off"
        elif "SOURCE_MISMATCH" in codes:
            source = "different"
        else:
            source = "unknown" if unknown or row_issues else "match"
        require(world["source"] == source, "Inconsistent row selection")

    issues = codes - UNCERTAIN - {"SOURCE_MISMATCH"}
    expected = "mismatch" if issues else "unknown" if unknown else "match"
    require(world["value"] == expected, "Inconsistent return value")
    require(not issues or max_visible > 0, "Missing observation for value finding")
    require(not unstable or bool(issues), "Unstable outputs cannot both meet the expectation")
    if deny:
        require(issues <= {"DENIAL_NOT_ENFORCED"}, "Unexpected refusal finding")
        require(unknown or (status == "ok") == bool(issues), "Inconsistent refusal status")
    elif status == "denied":
        require(issues == {"UNEXPECTED_DENIAL"}, "Inconsistent denial status")
    elif unknown:
        # A visible wrong value may fail even when a repeat is unavailable.
        require(
            issues <= {"UNEXPECTED_DENIAL", "EXTRA_FIELDS", "VALUE_MISMATCH"}
            and len(issues) <= max_visible
            and not {"EXTRA_FIELDS", "VALUE_MISMATCH"} <= issues,
            "Inconsistent partial observation",
        )
    elif issues:
        expected_issues = issues & {"EXTRA_FIELDS", "MISSING_FIELDS"}
        if kind == "invariant" and world["relation"] == "changed":
            expected_issues.add("INVARIANT_CHANGED")
        elif kind == "responsive" and world["relation"] == "same":
            expected_issues.add("RESPONSIVE_STUCK")
        elif not expected_issues:
            expected_issues.add("VALUE_MISMATCH")
        require(issues == expected_issues, "Inconsistent value findings")

    relation = world["relation"]
    require((relation == "none") == (kind == "base" or deny), "Inconsistent response relation")
    if kind in ("invariant", "responsive"):
        known = base["status"] == status == "ok"
        require((relation != "unknown") == known, "Inconsistent response relation")
        if known and kind == "invariant":
            _check_comparison(base, world, relation)
        elif relation == "same":
            require(not base["value"] == world["value"] == "match", "Responsive output must change")


def _validate_side(side: Obj, traced: bool, expected_rows: int | None) -> None:
    keys(side, {"verdict", "incomplete", "worlds", "findings"})
    _select(side["verdict"], STATES)
    require(type(side["incomplete"]) is bool, "Invalid coverage flag")
    worlds = _list(side["worlds"])
    require(3 <= len(worlds) <= MAX_WORLDS, "Invalid report size")
    seen = set()
    kinds = set()
    findings = []
    for i, world in enumerate(worlds):
        keys(
            world,
            {"id", "kind", "calls", "status", "value", "source", "relation", "verdict", "codes"}
            | ({"fetches"} if expected_rows is not None else set()),
            {"expect_no_rows"},
        )
        _ids(world["id"])
        _select(world["kind"], {"base", "invariant", "responsive", "deny"})
        _select(world["status"], {"ok", "denied", "unknown"})
        _select(world["value"], {"match", "mismatch", "unknown"})
        _select(world["source"], {"off", "match", "different", "unknown"})
        _select(world["relation"], {"none", "same", "changed", "unknown"})
        _select(world["verdict"], STATES)
        require(type(world["calls"]) is int and 0 <= world["calls"] <= 2, "Expected call count")
        require(world["id"] not in seen, "Duplicate report condition")
        require((world["id"] == "base") == (i == 0) == (world["kind"] == "base"), "Invalid base condition")
        seen.add(world["id"])
        kinds.add(world["kind"])
        codes = _list(world["codes"])
        require(len(codes) <= len(CODES), "Unexpected number of findings")
        for code in codes:
            _select(code, CODES)
            findings.append({"probe": world["id"], "code": code})
        require(len(set(codes)) == len(codes), "Duplicate report finding")
        actual = worst("review" if code in UNCERTAIN else "fail" for code in codes)
        require(world["verdict"] == actual, "Inconsistent condition decision")
        _check_observation(world, worlds[0], traced, expected_rows)
    require({"invariant", "responsive"} <= kinds, "Missing report condition")
    require(side["findings"] == findings, "Inconsistent issue list")
    require(
        side["incomplete"] == any(item["code"] in UNCERTAIN for item in findings), "Inconsistent coverage"
    )
    require(side["verdict"] == worst(w["verdict"] for w in worlds), "Inconsistent version decision")


def validate_report(report: Obj) -> None:
    canonical(report)
    keys(report, {"format", "suite", "contract_sha256", "before", "after", "verdict", "summary", "cases"})
    require(
        report["format"] in (REPORT, OBSERVED_REPORT, FETCH_REPORT), "Expected unmodified compare() output"
    )
    _ids(report["suite"], report["before"], report["after"])
    digest = report["contract_sha256"]
    require(
        type(digest) is str and re.fullmatch(r"[0-9a-f]{64}", digest) is not None,
        "Invalid contract fingerprint",
    )
    _select(report["verdict"], STATES)
    numbers = {"cases", "baseline_calls", "candidate_calls", "expected_calls_per_build"}
    summary = report["summary"]
    keys(summary, numbers | {"transitions", "candidate", "evidence"})
    _counts({k: summary[k] for k in numbers}, numbers)
    _counts(summary["transitions"], STEPS)
    _counts(summary["candidate"], STATES)
    cases = _list(report["cases"])
    require(len(cases) == summary["cases"] and bool(cases), "Invalid report size")
    require(report["before"] != report["after"], "Build names must differ")
    require(summary["expected_calls_per_build"] <= 2 * MAX_WORLDS, "Too many report conditions")
    seen = set()
    version2 = False
    detailed = False
    for case in cases:
        keys(
            case,
            {"id", "tool", "requires_sources", "before", "after", "transition", "gate", "output_delta"},
            {"expected_rows"},
        )
        _ids(case["id"], case["tool"])
        require(type(case["requires_sources"]) is bool, "Expected evidence selection flag")
        _select(case["gate"], STATES)
        _select(case["transition"], STEPS)
        require(case["id"] not in seen, "Duplicate report case")
        seen.add(case["id"])
        left, right = case["before"], case["after"]
        expected_rows = case.get("expected_rows")
        if "expected_rows" in case:
            detailed = True
            require(
                case["requires_sources"]
                and type(expected_rows) is int
                and 1 <= expected_rows <= MAX_FETCHES,
                "Invalid expected source count",
            )
        _validate_side(left, case["requires_sources"], expected_rows)
        _validate_side(right, case["requires_sources"], expected_rows)
        require((case["transition"], case["gate"]) == decision(left, right), "Inconsistent case decision")
        require(len(left["worlds"]) == len(right["worlds"]), "Invalid report contexts")
        keys(case["output_delta"], {w["id"] for w in left["worlds"]})
        for a, b in zip(left["worlds"], right["worlds"], strict=True):
            require((a["id"], a["kind"]) == (b["id"], b["kind"]), "Mismatched report conditions")
            require(a.get("expect_no_rows") == b.get("expect_no_rows"), "Mismatched refusal evidence rule")
            version2 = version2 or "expect_no_rows" in a
            change = case["output_delta"][a["id"]]
            _select(change, {"same", "changed", "unknown"})
            states = (a["status"], b["status"])
            require((change == "unknown") == ("unknown" in states), "Inconsistent output change")
            if change != "unknown":
                _check_comparison(a, b, change)
                # Compare base and probe in each build and across builds.
                # Three equalities among these four edges force the fourth.
                edges = (a["relation"], b["relation"], case["output_delta"]["base"], change)
                require(edges.count("same") != 3, "Conflicting output comparisons")
    require(
        report["format"] == (FETCH_REPORT if detailed else OBSERVED_REPORT if version2 else REPORT),
        "Inconsistent report format",
    )
    # A report is for presentation, not a signature. Still prevent a stale
    # or hand-edited aggregate from contradicting its own per-condition data.
    require(report["verdict"] == worst(c["gate"] for c in cases), "Inconsistent overall decision")
    require(
        summary["transitions"] == {t: sum(c["transition"] == t for c in cases) for t in STEPS},
        "Inconsistent transition counts",
    )
    require(
        summary["candidate"] == {t: sum(c["after"]["verdict"] == t for c in cases) for t in STATES},
        "Inconsistent candidate counts",
    )
    require(
        canonical(summary["evidence"])
        == canonical({side: evidence_counts(cases, side) for side in ("before", "after")}),
        "Inconsistent evidence totals",
    )
    for side, key in (("before", "baseline_calls"), ("after", "candidate_calls")):
        count = sum(w["calls"] for c in cases for w in c[side]["worlds"])
        require(summary[key] == count, "Inconsistent call totals")
    require(
        summary["expected_calls_per_build"] == 2 * sum(len(c["output_delta"]) for c in cases),
        "Inconsistent expected calls",
    )
