"""Compare a fixed read-only MCP contract over two synthetic data projections."""

from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import dataclass
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path

from mcp import Client
from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from experiments.catalog.catalog import MANIFEST, lookup
from rowprobekit import canonical, capture_async, compare, save_report
from rowprobekit.mcp_sdk import call_tool

SERVER = ("OrderDesk", "1.0")
OUTPUT = Path(__file__).with_name("results.json")


@dataclass(frozen=True)
class Contact:
    phone: str


def fixture(probe: str, *, raw: bool) -> MCPServer:
    """The server definition is identical. Only the test database changes."""
    server = MCPServer(SERVER[0], version=SERVER[1], log_level="ERROR")

    @server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
    async def order_contact(order_id: int) -> Contact:
        """Get the order contact with only the last four digits visible."""
        return Contact(**lookup(probe, {"order_id": order_id}, raw=raw))

    return server


async def experiment():
    descriptions, protocols, requests = set(), set(), set()
    count = 0

    async def collect(build, *, raw: bool):
        async def observe(_case, probe, tool, args):
            nonlocal count
            async with Client(
                fixture(probe, raw=raw), cache=None, read_timeout_seconds=5, input_required_max_rounds=0
            ) as client:
                listing = await client.list_tools()
                (entry,) = listing.tools
                if entry.name != tool or not entry.output_schema or listing.next_cursor is not None:
                    raise ValueError("Unexpected tool listing")
                descriptions.add(canonical(entry.model_dump(mode="json")))
                protocols.add(client.protocol_version)
                requests.add(canonical([tool, args]))
                outcome = await call_tool(client, tool, args, expected_server=SERVER)
                if outcome["status"] != "ok" or set(outcome["data"]) != {"phone"}:
                    raise ValueError("The business result could not be independently decoded")
                count += 1
                return outcome

        return await capture_async(MANIFEST, build, observe)

    original = await collect("masked", raw=False)
    candidate = await collect("plain", raw=True)
    restored = await collect("restored", raw=False)
    if (len(descriptions), len(protocols), len(requests), count) != (1, 1, 1, 18):
        raise ValueError("Uncontrolled variation in this comparison")
    # Share only structural comparisons and a fingerprint of a public tool definition.
    reports = {
        "change": compare(MANIFEST, original, candidate),
        "repair": compare(MANIFEST, candidate, restored),
        "control": compare(MANIFEST, original, restored),
    }
    summary = {
        "sdk": version("mcp"),
        "protocol": next(iter(protocols)),
        "tool_definition_sha256": sha256(next(iter(descriptions))).hexdigest(),
        "distinct_definitions": len(descriptions),
        "distinct_tool_and_args": len(requests),
        "sdk_calls": count,
        "checks": {
            name: {
                "verdict": doc["verdict"],
                "transition": doc["cases"][0]["transition"],
                "candidate_findings": doc["cases"][0]["after"]["findings"],
            }
            for name, doc in reports.items()
        },
    }
    return summary, reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify the saved, payload-free summary.")
    parser.add_argument("--out", type=Path, help="New directory to hold the three comparisons.")
    args = parser.parse_args()
    summary, reports = asyncio.run(experiment())
    if args.check and summary != json.loads(OUTPUT.read_bytes()):
        raise SystemExit("Reproduction differs. Inspect the fixture and SDK.")
    if args.out:
        args.out.mkdir(parents=True, exist_ok=False)
        for name, report in reports.items():
            save_report(report, args.out / name)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
