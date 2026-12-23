"""Observe nine local builds of a read-only regional dispatch lookup."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections import Counter
from contextlib import closing
from importlib.metadata import version
from typing import Annotated

from mcp import Client
from mcp.server import MCPServer
from mcp.types import CallToolResult, TextContent, ToolAnnotations

from rowprobekit import bind_fixture, canonical, capture_async, compare, denied, ok, unavailable
from rowprobekit.engine import worst
from rowprobekit.mcp_sdk import call_tool
from rowprobekit.spec import SPEC, worlds

SERVER = ("Dispatch", "1.0")
TOOL = "dispatch_lookup"
SCENARIOS = (
    "baseline",
    "compatible",
    "hidden",
    "plaintext",
    "revoked",
    "declaration",
    "expanded",
    "incomplete",
    "reduced",
)

# Regional systems reuse local waybill numbers. Both contacts end in the same four digits.
SEED = [
    {
        "source": "row_e",
        "region": "east",
        "waybill": "parcel_a",
        "state": "transit",
        "contact": "demo_e_2417",
    },
    {
        "source": "row_w",
        "region": "west",
        "waybill": "parcel_a",
        "state": "transit",
        "contact": "demo_w_2417",
    },
]


def _plan() -> tuple[dict, dict]:
    """Write expectations separately from the query, its grants and the SQLite observer."""
    cases, fixtures = [], {}
    for role in ("support", "routing"):
        for region, source in (("east", "row_e"), ("west", "row_w")):
            label = f"{role}-{region}"
            expected = {"state": "transit"}
            if role == "support":
                expected["contact"] = "****2417"
            case = {
                "id": label,
                "tool": TOOL,
                "args": {"waybill": "parcel_a"},
                "expect": expected,
                "sources": [source],
                "probes": [
                    {"id": "neighbor", "kind": "invariant"},
                    {"id": "target", "kind": "responsive", "expect": {**expected, "state": "delivered"}},
                    {"id": "withdrawn", "kind": "deny"},
                ],
            }
            cases.append(case)
            fixtures[label] = {}
            for probe in worlds(case):
                key = probe["id"]
                rows = [row.copy() for row in SEED]
                for row in rows:
                    if key == "neighbor" and row["region"] != region:
                        row["state"] = "held"
                    if key == "target" and row["region"] == region:
                        row["state"] = "delivered"
                fixtures[label][key] = {
                    "role": role,
                    "region": region,
                    "assigned": key != "withdrawn",
                    "rows": rows,
                }
    return bind_fixture({"format": SPEC, "name": "dispatch", "cases": cases}, fixtures), fixtures


def _iam(build: str) -> list[dict]:
    """Independent synthetic IAM export. The nine-build comparison leaves audit untested."""
    grants = [
        ("support", "east", "state"),
        ("support", "east", "contact_tail"),
        ("support", "west", "state"),
        ("support", "west", "contact_tail"),
        ("routing", "east", "state"),
        ("routing", "west", "state"),
        ("audit", "east", "state"),
    ]
    if build == "expanded":
        grants.append(("audit", "west", "state"))
    if build == "reduced":
        grants.remove(("audit", "east", "state"))
    return [
        {
            "role": role,
            "system": "dispatch",
            "feature": "lookup",
            "field": field,
            "action": "read",
            "region": region,
        }
        for role, region, field in grants
    ]


def _seed(db: sqlite3.Connection, rows: list[dict]) -> list[str]:
    db.execute(
        "CREATE TABLE parcels (source TEXT UNIQUE, region TEXT, waybill TEXT, state TEXT, "
        "contact TEXT, PRIMARY KEY (region, waybill))"
    )
    db.executemany("INSERT INTO parcels VALUES (:source, :region, :waybill, :state, :contact)", rows)
    db.commit()
    db.execute("PRAGMA query_only = ON")
    selected = []

    # Record fetched rows before the tool can discard any. Never take source claims from MCP.
    def observe(cursor, values):
        row = dict(sqlite3.Row(cursor, values))
        selected.append(row.pop("source"))
        return row

    db.row_factory = observe
    return selected


def _reply(data: dict, *, omit_text: bool = False) -> CallToolResult:
    blocks = [] if omit_text else [TextContent(text=json.dumps(data))]
    return CallToolResult(content=blocks, structured_content=data)


def _server(db: sqlite3.Connection, build: str, session: dict, grants: list[dict]) -> MCPServer:
    server = MCPServer(SERVER[0], version=SERVER[1], log_level="ERROR")
    description = "Return regional shipment progress and the permitted contact suffix."
    if build == "declaration":
        description = "Check delivery progress and, if permitted, the last four contact digits."
    role, region, assigned = session["role"], session["region"], session["assigned"]
    # Coverage study only. A faulty audit check uses the home office even for a western request.
    scope = "east" if build == "audit_region" and role == "audit" and region == "west" else region
    fields = {
        g["field"]
        for g in grants
        if (g["role"], g["region"], g["system"], g["feature"], g["action"])
        == (role, scope, "dispatch", "lookup", "read")
    }
    if build == "audit_field" and role == "audit" and "state" in fields:
        fields.add("contact_tail")

    @server.tool(
        description=description, annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False)
    )
    async def dispatch_lookup(waybill: str) -> Annotated[CallToolResult, dict[str, str]]:
        if "state" not in fields or (not assigned and build not in ("revoked", "late")):
            missing = build == "incomplete" and (role, region) == ("routing", "west")
            return _reply({"status": "denied"}, omit_text=missing)

        columns = "source, region, state" + (", contact" if "contact_tail" in fields else "")
        query = f"SELECT {columns} FROM parcels WHERE "
        if build == "hidden":
            rows = db.execute(query + "waybill = ?", (waybill,)).fetchall()
        elif build in ("compatible", "early"):
            rows = db.execute(query + "(region, waybill) = (?, ?)", (region, waybill)).fetchall()
        else:
            rows = db.execute(query + "region = ? AND waybill = ?", (region, waybill)).fetchall()
        if build == "late" and not assigned:
            # The refusal study moves the assignment check past the fetch, keeping the exact reply.
            return _reply({"status": "denied"})
        # Even the broad query yields the correct response after filtering in application code.
        (row,) = [r for r in rows if r["region"] == region]
        result = {"state": row["state"]}
        if "contact_tail" in fields:
            result["contact"] = row["contact"] if build == "plaintext" else "****" + row["contact"][-4:]
        return _reply(result)

    return server


def _observation(outcome: dict, selected: list[str] | None, *, trace_refusal: bool = False) -> dict:
    if outcome["status"] != "ok":
        return unavailable()
    data = outcome["data"]
    if data == {"status": "denied"}:
        if trace_refusal:
            return denied(sources=selected)
        return unavailable() if selected else denied()
    return ok(data, selected)


async def _collect(contract: dict, fixtures: dict, build: str) -> tuple[dict, dict]:
    grants = _iam(build)
    definitions = {}
    traced = {
        (case["id"], probe["id"])
        for case in contract["cases"]
        for probe in case["probes"]
        if probe.get("expect_no_rows") is True
    }

    async def observe(case, probe, tool, args):
        snapshot = fixtures[case][probe]
        trace_refusal = (case, probe) in traced
        with closing(sqlite3.connect(":memory:")) as db:
            selected = _seed(db, snapshot["rows"])
            if trace_refusal and build == "unseen":
                # Disable tracing before the call. Preserve None to distinguish missing from empty.
                db.row_factory = sqlite3.Row
                selected = None
            session = {key: snapshot[key] for key in ("role", "region", "assigned")}
            server = _server(db, build, session, grants)
            async with Client(
                server, cache=None, read_timeout_seconds=5, input_required_max_rounds=0
            ) as client:
                listing = await client.list_tools()
                (entry,) = listing.tools
                if listing.next_cursor is not None or entry.name != tool or not entry.output_schema:
                    raise ValueError("Expected one typed dispatch tool")
                definition = entry.model_dump(mode="json", by_alias=True, exclude_none=True)
                definitions[client.protocol_version, canonical(definition)] = definition
                outcome = await call_tool(client, tool, args, expected_server=SERVER)
                return _observation(outcome, selected, trace_refusal=trace_refusal)

    capture = await capture_async(bind_fixture(contract, fixtures), build, observe)
    if len(definitions) != 1:
        raise ValueError("Inconsistent tool definition or protocol within a dispatch build")
    (definition,) = definitions.values()
    return capture, {
        "format": "rowprobekit/surface-v1",
        "build": capture["build"],
        "tools": [{"id": TOOL, "definition": definition, "grants": grants}],
    }


async def generate() -> tuple[dict, dict, dict]:
    """Return the bound contract, synthetic local captures and observed surfaces keyed by build."""
    if version("mcp") != "2.1.1":
        raise RuntimeError("The dispatch experiment requires mcp==2.1.1")
    contract, fixtures = _plan()
    captures, surfaces = {}, {}
    for build in SCENARIOS:
        captures[build], surfaces[build] = await _collect(contract, fixtures, build)
    return contract, captures, surfaces


def main() -> None:
    contract, captures, surfaces = asyncio.run(generate())
    baseline = captures["baseline"]
    reference = surfaces["baseline"]["tools"][0]["definition"]
    for name, run in captures.items():
        side = "before" if name == "baseline" else "after"
        report = compare(contract, baseline, captures["compatible"] if side == "before" else run)
        cases = [case[side] for case in report["cases"]]
        (tool,) = surfaces[name]["tools"]
        print(
            json.dumps(
                {
                    "build": name,
                    "calls": len(run["events"]),
                    "behavior": worst(case["verdict"] for case in cases),
                    "findings": Counter(f["code"] for case in cases for f in case["findings"]),
                    "definition_changed": tool["definition"] != reference,
                    "grants": len(tool["grants"]),
                }
            )
        )


if __name__ == "__main__":
    main()
