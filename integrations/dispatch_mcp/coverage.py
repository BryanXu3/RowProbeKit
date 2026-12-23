"""Measure which of two fixed audit-role regressions three progressively stronger suites detect."""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from copy import deepcopy
from importlib.metadata import version

from integrations.dispatch_mcp import run
from rowprobekit import bind_fixture, canonical, compare
from rowprobekit.spec import worlds

PROFILES = ("original", "mapped", "boundary")
BUILDS = ("baseline", "compatible", "audit_field", "audit_region")


def _link(case: str, role: str, region: str, *fields: str) -> dict:
    """The reviewer's mapping is written independently of the IAM export and observations."""
    return {
        "case": case,
        "tool": "dispatch_lookup",
        "grants": [
            {
                "role": role,
                "system": "dispatch",
                "feature": "lookup",
                "field": field,
                "action": "read",
                "region": region,
            }
            for field in fields
        ],
    }


def _plan(profile: str) -> tuple[dict, dict, list[dict]]:
    contract, fixtures = run._plan()
    links = [
        _link("support-east", "support", "east", "state", "contact_tail"),
        _link("support-west", "support", "west", "state", "contact_tail"),
        _link("routing-east", "routing", "east", "state"),
        _link("routing-west", "routing", "west", "state"),
    ]
    if profile == "original":
        return contract, fixtures, links
    if profile not in ("mapped", "boundary"):
        raise ValueError("Unknown coverage profile")

    audit = {
        "id": "audit-east",
        "tool": "dispatch_lookup",
        "args": {"waybill": "parcel_a"},
        "expect": {"state": "transit"},
        "sources": ["row_e"],
        "probes": [
            {"id": "neighbor", "kind": "invariant"},
            {"id": "target", "kind": "responsive", "expect": {"state": "delivered"}},
            {"id": "withdrawn", "kind": "deny"},
        ],
    }
    links.append(_link("audit-east", "audit", "east", "state"))
    # Replay precisely the same regional data as routing-east, with a different assigned role.
    snapshots = deepcopy(fixtures["routing-east"])
    for snapshot in snapshots.values():
        snapshot["role"] = "audit"
    if profile == "boundary":
        audit["probes"].append({"id": "outside", "kind": "deny"})
        snapshots["outside"] = {**deepcopy(snapshots["base"]), "region": "west"}
    fixtures["audit-east"] = snapshots
    extended = {
        "name": contract["name"],
        "format": contract["format"],
        "cases": [*contract["cases"], audit],
    }
    return bind_fixture(extended, fixtures), fixtures, links


async def coverage_study() -> dict:
    """Return fresh, fixture-bound captures, surfaces and manual case links for each suite."""
    if version("mcp") != "2.1.1":
        raise RuntimeError("The dispatch experiment requires mcp==2.1.1")
    study, tools, requests = {}, set(), set()
    for profile in PROFILES:
        contract, fixtures, links = _plan(profile)
        requests.update(canonical([case["tool"], case["args"]]) for case in contract["cases"])
        captures, surfaces = {}, {}
        for build in BUILDS:
            captures[build], surfaces[build] = await run._collect(contract, fixtures, build)
            tools.add(canonical(surfaces[build]["tools"]))
        study[profile] = contract, captures, surfaces, links
    if len(tools) != 1 or len(requests) != 1:
        raise ValueError("Unexpected change in tool definitions, IAM grants or requests")
    return study


def main() -> None:
    for profile, (contract, captures, surfaces, links) in asyncio.run(coverage_study()).items():
        approved = {canonical(row) for row in surfaces["baseline"]["tools"][0]["grants"]}
        mapped = {canonical(row) for link in links for row in link["grants"]}
        summary = {
            "profile": profile,
            "cases": len(contract["cases"]),
            "conditions": sum(len(worlds(case)) for case in contract["cases"]),
            "tool_calls": sum(len(capture["events"]) for capture in captures.values()),
            "mapped_grants": len(approved & mapped),
            "approved_grants": len(approved),
            "checks": {},
        }
        for build in ("compatible", "audit_field", "audit_region"):
            report = compare(contract, captures["baseline"], captures[build])
            codes = Counter(f["code"] for c in report["cases"] for f in c["after"]["findings"])
            summary["checks"][build] = {"behavior": report["verdict"], "findings": codes}
        print(json.dumps(summary))


if __name__ == "__main__":
    main()
