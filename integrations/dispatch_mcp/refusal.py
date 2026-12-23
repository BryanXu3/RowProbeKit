"""Compare identical MCP refusals with empty, nonempty and unavailable business-row observations."""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from importlib.metadata import version

from integrations.dispatch_mcp import coverage, run
from rowprobekit import bind_fixture, canonical, compare, validate
from rowprobekit.spec import ATTEMPTS, index_run, worlds

BUILDS = ("baseline", "early", "late", "unseen")


async def refusal_study() -> tuple[dict, dict, dict, list[dict]]:
    """Keep the four original sessions and require independent row evidence only on withdrawal."""
    if version("mcp") != "2.1.1":
        raise RuntimeError("The dispatch experiment requires mcp==2.1.1")
    contract, fixtures, links = coverage._plan("original")
    for case in contract["cases"]:
        for probe in case["probes"]:
            if probe["id"] == "withdrawn":
                probe["expect_no_rows"] = True
    contract = bind_fixture(contract, fixtures)
    captures, surfaces = {}, {}
    for build in BUILDS:
        captures[build], surfaces[build] = await run._collect(contract, fixtures, build)
    requests = {canonical([case["tool"], case["args"]]) for case in contract["cases"]}
    definitions = {canonical(surface["tools"]) for surface in surfaces.values()}
    if len(requests) != 1 or len(definitions) != 1:
        raise ValueError("Unexpected change in tool definitions, IAM grants or requests")
    return contract, captures, surfaces, links


def responses_match(contract: dict, capture: dict) -> bool:
    """Check every business response against its expectation, ignoring only observer-supplied rows."""
    observed = index_run(contract, validate(contract), capture)
    for case in contract["cases"]:
        for probe in worlds(case):
            if probe["kind"] == "deny":
                expected = {"status": "denied"}
            else:
                expected = {"status": "ok", "data": probe.get("expect", case["expect"])}
            for attempt in ATTEMPTS:
                result = observed.get((case["id"], probe["id"], attempt), {})
                response = {key: value for key, value in result.items() if key != "sources"}
                if canonical(response) != canonical(expected):
                    return False
    return True


def main() -> None:
    contract, captures, _, _ = asyncio.run(refusal_study())
    for build in ("early", "late", "unseen"):
        report = compare(contract, captures["baseline"], captures[build])
        summary = {
            "build": build,
            "calls": report["summary"]["candidate_calls"],
            "responses_match": responses_match(contract, captures[build]),
            "verdict": report["verdict"],
            "refusal_rows": report["summary"]["evidence"]["after"]["refusal_rows"],
            "findings": Counter(f["code"] for case in report["cases"] for f in case["after"]["findings"]),
        }
        print(json.dumps(summary))


if __name__ == "__main__":
    main()
