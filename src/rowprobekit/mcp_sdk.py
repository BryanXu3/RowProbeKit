"""Optional adapter for MCP tools that return matching JSON in both channels."""

from .record import ok, unavailable
from .spec import InputError, Obj, canonical, loads

try:
    from mcp import Client, MCPError
    from mcp.types import CallToolResult, TextContent
    from pydantic import ValidationError
except ImportError as exc:
    raise ImportError(
        "The RowProbeKit MCP adapter needs the optional Python SDK. "
        "Install it in this environment with python -m pip install 'mcp==2.1.1'",
        name=__name__,
    ) from exc

__all__ = ["adapt_result", "call_tool"]

_RESULT_FIELDS = {"content", "structured_content", "meta", "is_error", "result_type"}
_TEXT_FIELDS = {"type", "text", "annotations", "meta"}


def adapt_result(result: CallToolResult, *, expected_server: tuple[str, str] | None = None) -> Obj:
    """Return the full business object only when the two channels agree.

    Configure the expected serverInfo (name, version) from the fixture. Use
    None for results without metadata. Tool errors never attest a denial.
    """
    if not isinstance(result, CallToolResult) or result.is_error or result.result_type != "complete":
        return unavailable()
    if result.model_extra or result.model_fields_set - _RESULT_FIELDS or len(result.content) != 1:
        return unavailable()
    expected_meta = None
    if expected_server is not None:
        name, version = expected_server
        expected_meta = {"io.modelcontextprotocol/serverInfo": {"name": name, "version": version}}
    if result.meta != expected_meta:
        return unavailable()
    block = result.content[0]
    if not isinstance(block, TextContent) or block.type != "text" or block.annotations is not None:
        return unavailable()
    if block.meta is not None or block.model_extra or block.model_fields_set - _TEXT_FIELDS:
        return unavailable()
    try:
        data = loads(block.text)
        if canonical(data) != canonical(result.structured_content):
            return unavailable()
    except InputError:
        return unavailable()
    return ok(data)


async def call_tool(
    client: Client, name: str, args: Obj, *, expected_server: tuple[str, str] | None = None
) -> Obj:
    """Observe a tool through an already connected SDK client. The caller owns timeouts."""
    try:
        result = await client.call_tool(name, args)
    except (MCPError, TimeoutError, ValidationError, RuntimeError):
        # SDK 2.1.1 raises RuntimeError for output schema mismatches and
        # exhausted input rounds. Do not put raw exception details in a capture.
        return unavailable()
    return adapt_result(result, expected_server=expected_server)
