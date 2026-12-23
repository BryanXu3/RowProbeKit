"""A read-only MCP tool whose output can accidentally depend on a different loan."""

from dataclasses import dataclass, replace
from typing import Any

from mcp import Client
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from rowprobekit import canonical, capture_async, compare
from rowprobekit.mcp_sdk import call_tool

SERVER = ("Library", "1.0")
CONTRACT = {
    "format": "rowprobekit/v1",
    "name": "library",
    "cases": [
        {
            "id": "renewal",
            "tool": "renewal_status",
            "args": {"loan_id": "L01"},
            "expect": {"renewals_left": 1, "may_renew": True},
            "probes": [
                {"id": "other-renewed", "kind": "invariant"},
                {
                    "id": "target-renewed",
                    "kind": "responsive",
                    "expect": {"renewals_left": 0, "may_renew": False},
                },
            ],
        }
    ],
}


@dataclass(frozen=True)
class Loan:
    loan_id: str
    title_id: str
    renewals_used: int


@dataclass(frozen=True)
class RenewalStatus:
    renewals_left: int
    may_renew: bool


TARGET = Loan("L01", "T07", 1)
OTHER = Loan("L02", "T07", 0)
WORLDS = {
    "base": (TARGET, OTHER),
    "other-renewed": (TARGET, replace(OTHER, renewals_used=1)),
    "target-renewed": (replace(TARGET, renewals_used=2), OTHER),
}


def library_server(loans: tuple[Loan, ...], *, by_title: bool) -> MCPServer:
    """The world is a fixture. Only the loan ID crosses the tool interface."""
    server = MCPServer(SERVER[0], version=SERVER[1], log_level="ERROR")

    @server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
    async def renewal_status(loan_id: str) -> RenewalStatus:
        """Check how many of the two renewals remain on a library loan."""
        target = next((loan for loan in loans if loan.loan_id == loan_id), None)
        if target is None:
            raise ToolError("Unknown loan")
        used = target.renewals_used
        if by_title:
            # Deliberate regression. A title may have multiple copies on loan.
            used = sum(loan.renewals_used for loan in loans if loan.title_id == target.title_id)
        left = max(0, 2 - used)
        return RenewalStatus(left, left > 0)

    return server


async def run(*, control: bool = False) -> dict[str, Any]:
    """Use fresh in-process MCP clients and servers for every observation."""
    definitions: set[tuple[str, bytes]] = set()

    async def collect(build: str, *, by_title: bool) -> dict[str, Any]:
        async def observe(_case: str, probe: str, tool: str, args: dict) -> dict:
            server = library_server(WORLDS[probe], by_title=by_title)
            async with Client(
                server, cache=None, read_timeout_seconds=5, input_required_max_rounds=0
            ) as client:
                listing = await client.list_tools()
                (entry,) = listing.tools
                if listing.next_cursor is not None or entry.name != tool or not entry.output_schema:
                    raise ValueError("Expected a single, typed library tool")
                definitions.add((client.protocol_version, canonical(entry.model_dump(mode="json"))))
                return await call_tool(client, tool, args, expected_server=SERVER)

        return await capture_async(CONTRACT, build, observe)

    before = await collect("per-loan", by_title=False)
    after = await collect("per-loan-control" if control else "per-title", by_title=not control)
    if len(definitions) != 1:
        raise ValueError("Inconsistent MCP protocol or tool definition across observations")
    return compare(CONTRACT, before, after)
