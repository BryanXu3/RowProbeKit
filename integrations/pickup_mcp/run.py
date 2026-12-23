"""Exercise the same MCP declaration and synthetic grant over six local builds."""

import json
from importlib.metadata import version
from typing import Annotated

from mcp import Client
from mcp.server import MCPServer
from mcp.types import CallToolResult, TextContent, ToolAnnotations

from rowprobekit import (
    LookupRefused,
    LookupUnavailable,
    QueryExample,
    canonical,
    pin,
    review,
    validate_review,
)
from rowprobekit.mcp_sdk import call_tool
from rowprobekit.query import pickup_fixture

SERVER = ("Pickup", "1.0")
GRANT = {
    "role": "customer",
    "system": "pickup",
    "feature": "lookup",
    "field": "ready",
    "action": "read",
    "region": "north",
}
# Query method and whether to omit the text block. The service never receives build or probe names.
CANDIDATES = {
    "control": ("exact", False),
    "filter": ("filter", False),
    "late": ("late", False),
    "exact_no_text": ("exact", True),
    "filter_no_text": ("filter", True),
}


def pickup_server(db, query, *, site, account, allowed, omit_text=False) -> MCPServer:
    """Bind a trusted session and the trial's connection. Only the ticket crosses MCP."""
    server = MCPServer(SERVER[0], version=SERVER[1], log_level="ERROR")

    @server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
    async def lookup(ticket: str) -> Annotated[CallToolResult, dict[str, bool | str]]:
        """Check whether this ticket is ready for pickup."""
        where = {"site": site, "account": account, "ticket": ticket}
        try:
            data = query(db, {"allowed": allowed, "where": where})
        except LookupRefused:
            data = {"status": "denied"}
        blocks = [] if omit_text else [TextContent(text=json.dumps(data))]
        return CallToolResult(content=blocks, structured_content=data)

    return server


async def collect(trial, build, query, *, omit_text=False):
    """Return a private capture, its observed surface and the negotiated protocol."""
    definitions = {}

    async def observe(db, request):
        where = request["where"]
        server = pickup_server(
            db,
            query,
            site=where["site"],
            account=where["account"],
            allowed=request["allowed"],
            omit_text=omit_text,
        )
        async with Client(
            server, cache=None, read_timeout_seconds=5, input_required_max_rounds=0
        ) as client:
            listing = await client.list_tools()
            (tool,) = listing.tools
            if listing.next_cursor is not None or tool.name != "lookup" or not tool.output_schema:
                raise ValueError("Expected one typed lookup tool")
            definition = tool.model_dump(mode="json", by_alias=True, exclude_none=True)
            definitions[client.protocol_version, canonical(definition)] = definition
            result = await call_tool(client, tool.name, {"ticket": where["ticket"]}, expected_server=SERVER)
        if result["status"] != "ok":
            raise LookupUnavailable()
        if result["data"] == {"status": "denied"}:
            raise LookupRefused()
        return result["data"]

    capture = await trial.capture_async(build, observe)
    if len(definitions) != 1:
        raise ValueError("MCP protocol or tool definition changed during replay")
    (protocol, _), definition = definitions.popitem()
    tool = {"id": "lookup", "definition": definition, "grants": [GRANT.copy()]}
    surface = {"format": "rowprobekit/surface-v1", "build": build, "tools": [tool]}
    return capture, surface, protocol


async def experiment() -> dict:
    """Pin the exact baseline once and return only the five redacted reviews."""
    if version("mcp") != "2.1.1":
        raise RuntimeError("This example requires mcp==2.1.1")
    fixture = pickup_fixture()
    exact = QueryExample(fixture, method="exact")
    trial = exact.trial
    baseline, surface, protocol = await collect(trial, "baseline", exact.candidate)
    approval = pin(trial.contract, baseline, surface)
    reviews = {}
    for build, (method, omit_text) in CANDIDATES.items():
        query = QueryExample(fixture, method=method).candidate
        capture, current, negotiated = await collect(trial, build, query, omit_text=omit_text)
        if protocol != negotiated or canonical(surface["tools"]) != canonical(current["tools"]):
            raise ValueError("Expected a fixed MCP protocol, definition and grant")
        receipt = review(trial.contract, baseline, capture, approval, current)
        validate_review(receipt)
        reviews[build] = receipt
    return reviews
