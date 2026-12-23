"""Capture local SDK decisions for the release view, with no raw tool data."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from integrations.dispatch_mcp.coverage import coverage_study  # noqa: E402
from integrations.dispatch_mcp.refusal import refusal_study, responses_match  # noqa: E402
from integrations.dispatch_mcp.run import generate  # noqa: E402
from rowprobekit import pin, review, validate, validate_review  # noqa: E402

TARGET = ROOT / "site/dispatch.json"


def evaluate(contract, observed, inventory, links, mode):
    baseline = observed["baseline"]
    mapping = {
        "format": "rowprobekit/coverage-v1",
        "mode": mode,
        "contract_sha256": validate(contract),
        "links": links,
    }
    lock = pin(contract, baseline, inventory["baseline"], coverage=mapping)
    output = {}
    for build, candidate in observed.items():
        if build == "baseline":
            continue
        receipt = review(contract, baseline, candidate, lock, inventory[build])
        validate_review(receipt)
        output[build] = receipt
    return output


async def study() -> dict:
    dispatch = await generate()
    suites = await coverage_study()
    refusals = await refusal_study()
    if not all(responses_match(refusals[0], run) for run in refusals[1].values()):
        raise ValueError("Refusal response controls changed")
    initial = suites["original"]
    if (
        dispatch[0] != initial[0]
        or dispatch[1]["baseline"] != initial[1]["baseline"]
        or dispatch[2]["baseline"] != initial[2]["baseline"]
    ):
        raise ValueError("The two experiments no longer have a shared starting point")
    return {
        "reviews": {**evaluate(*dispatch, initial[3], "report"), **evaluate(*refusals, "report")},
        "coverage": {k: evaluate(*v, "require") for k, v in suites.items()},
    }


def main(check: bool) -> None:
    results = asyncio.run(study())
    payload = json.dumps(results, sort_keys=True, separators=(",", ":")) + "\n"
    if check:
        if TARGET.read_text(encoding="utf-8") != payload:
            raise SystemExit(
                "Dispatch examples changed. Verify fixture, SDK and decisions before rebuilding."
            )
        print("All dispatch reviews match freshly captured SDK data.")
    else:
        TARGET.write_text(payload, encoding="utf-8")
    for name, item in results["reviews"].items():
        evidence = item["behavior"]["summary"]["evidence"]["after"]
        issues = "/".join(str(evidence[k]["mismatch"]) for k in ("eligible", "rows", "denials"))
        detail = "value/row/refusal mismatches " + issues
        if "refusal_rows" in evidence:
            selection = evidence["refusal_rows"]
            detail += f" | refusal rows {selection['mismatch']} wrong, {selection['unknown']} unknown"
        print(name, item["verdict"], detail, item["tools"][0]["codes"])

    for key, group in results["coverage"].items():
        print(key, {k: (v["behavior"]["verdict"], v["verdict"]) for k, v in group.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    main(parser.parse_args().check)
