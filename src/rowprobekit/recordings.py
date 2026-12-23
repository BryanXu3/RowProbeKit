"""Normalize recordings from one read-only lookup into a complete release review.

This optional adapter is for an existing test harness which already collects
two rounds. It never invokes a tool, infers a refusal from text or populates
missing events. The owner must supply public aliases, trusted fixtures and a
previously approved recording. See examples/recordings.py for the input shape.
"""

from __future__ import annotations

from .coverage import FORMAT as COVERAGE
from .record import denied, ok, unavailable
from .release import SURFACE, pin, review
from .spec import (
    CAPTURE,
    MAX_WORLDS,
    SPEC,
    Obj,
    bind_fixture,
    canonical,
    index_run,
    keys,
    require,
    sources,
    validate,
)


def _case(case: Obj, tool: str) -> Obj:
    keys(case, {"name", "query", "record", "rights", "worlds"})
    worlds = case["worlds"]
    require(type(worlds) is list and worlds, "Supply the conditions for each recording")
    for world in worlds:
        keys(world, {"name", "rule", "fixture", "expected"})
        require(world["rule"] in ("base", "same", "change", "deny"), "Unknown recording rule")
    base = [w for w in worlds if w["rule"] == "base"]
    require(len(base) == 1 and base[0]["name"] == "base", "Use one original condition named base")
    expected = base[0]["expected"]
    probes = []
    for world in worlds:
        rule, output = world["rule"], world["expected"]
        if rule == "base":
            continue
        probe = {"id": world["name"]}
        if rule == "same":
            require(
                canonical(output) == canonical(expected),
                "An unaffected condition changed its expected reply",
            )
            probe["kind"] = "invariant"
        elif rule == "change":
            probe.update(kind="responsive", expect=output)
        else:
            require(output is None, "Refusals cannot carry expected business values")
            probe.update(kind="deny", expect_no_rows=True)
        probes.append(probe)
    return {
        "id": case["name"],
        "tool": tool,
        "args": case["query"],
        "sources": [case["record"]],
        "expect": expected,
        "probes": probes,
    }


def _event(call: Obj, refusals: set[tuple[str, str]]) -> Obj:
    keys(call, {"case", "world", "round", "result", "reply", "picked"})
    name, world = call["case"], call["world"]
    require(type(name) is str and type(world) is str, "Use a valid recording case and condition")
    outcome, reply, rows = call["result"], call["reply"], call["picked"]
    if rows is not None:
        sources(rows, allow_empty=True)
        rows = sorted(rows)
    if outcome == "return":
        result = ok(reply, rows)
    elif outcome == "refuse":
        require(reply is None, "An explicit refusal cannot also carry a reply")
        # A refusal where success was required is already a confirmed failure.
        # Only planned denials have a distinct empty-row assertion in report-v2.
        result = denied(rows if (name, world) in refusals else None)
    else:
        require(
            outcome == "unknown" and reply is None and rows is None,
            "An unknown response cannot carry a reply or row evidence",
        )
        result = unavailable()
    return {"case": name, "probe": world, "attempt": call["round"], "result": result}


def _snapshot(snapshot: Obj, contract: Obj, digest: str, refusals: set[tuple[str, str]]) -> tuple[Obj, Obj]:
    canonical(snapshot)
    keys(snapshot, {"build", "definition", "rights", "calls"})
    calls = snapshot["calls"]
    require(type(calls) is list and len(calls) <= 2 * MAX_WORLDS, "Expected at most 2048 observations")
    capture = {
        "format": CAPTURE,
        "build": snapshot["build"],
        "contract_sha256": digest,
        "events": [_event(call, refusals) for call in calls],
    }
    # Validate IDs, types, duplicates and scheduled probes before sorting.
    index_run(contract, digest, capture)
    capture["events"].sort(key=lambda e: (e["attempt"], e["case"], e["probe"]))
    tool = {
        "id": contract["cases"][0]["tool"],
        "definition": snapshot["definition"],
        "grants": snapshot["rights"],
    }
    return capture, {"format": SURFACE, "build": snapshot["build"], "tools": [tool]}


def review_recordings(plan: Obj, approved: Obj, candidate: Obj, *, expected_lock: str | None = None) -> Obj:
    """Compare two already collected, single-tool recordings. Return a review-v1.

    The supplied plan names the one expected row and the exact grants per case.
    Require full declared coverage and an observed empty selection on denials.
    For subsequent runs pass the initial approval_sha256 from a protected source.
    Do not approve the baseline from an untrusted change being evaluated.
    """
    canonical(plan)
    keys(plan, {"suite", "tool", "cases"})
    cases, tool = plan["cases"], plan["tool"]
    require(type(cases) is list and 1 <= len(cases) <= MAX_WORLDS, "Expected a nonempty case list")
    raw = {"format": SPEC, "name": plan["suite"], "cases": [_case(c, tool) for c in cases]}
    contract = bind_fixture(raw, plan)
    digest = validate(contract)
    refusals = {(c["name"], w["name"]) for c in cases for w in c["worlds"] if w["rule"] == "deny"}
    links = [{"case": c["name"], "tool": tool, "grants": c["rights"]} for c in cases]
    coverage = {"format": COVERAGE, "mode": "require", "contract_sha256": digest, "links": links}
    before, surface = _snapshot(approved, contract, digest, refusals)
    approval = pin(contract, before, surface, coverage=coverage)
    after, current = _snapshot(candidate, contract, digest, refusals)
    return review(contract, before, after, approval, current, expected_lock=expected_lock)
