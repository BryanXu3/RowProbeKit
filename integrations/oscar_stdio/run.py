"""Launch the fixed local child through the official Python stdio client."""

import asyncio
import sys
from importlib.metadata import version
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from mcp import Client, StdioServerParameters

from integrations.oscar_orders.business import ensure
from rowprobekit.mcp_sdk import call_tool

from .playback import ROOT
from .reconcile import check_steps, read_evidence, summary
from .worker import REF_PATTERN, SERVER


def _check_tool(listing):
    (target,) = listing.tools
    schema = target.input_schema
    output = target.output_schema
    ensure(
        listing.next_cursor is None
        and target.name == "latest"
        and set(schema["properties"]) == {"ref"}
        and schema["required"] == ["ref"]
        and schema["properties"]["ref"].get("pattern") == REF_PATTERN
        and schema["properties"]["ref"].get("type") == "string"
        and output
        and set(output["properties"]) == {"status", "data"}
        and set(output["$defs"]["Amount"]["properties"]) == {"pence"}
        and target.annotations
        and target.annotations.read_only_hint is True
        and target.annotations.open_world_hint is False,
        "Unexpected local tool definition",
    )


async def _child(folder, scope, refs):
    params = StdioServerParameters(
        command=sys.executable, args=["-I", "-B", str(ROOT / "worker.py"), scope], cwd=folder
    )
    responses = []
    latencies = []
    start = perf_counter_ns()
    async with Client(params, cache=None, read_timeout_seconds=30, input_required_max_rounds=0) as app:
        _check_tool(await app.list_tools())
        protocol = app.protocol_version
        ready = perf_counter_ns()
        for ref in refs:
            tick = perf_counter_ns()
            result = await call_tool(app, "latest", {"ref": ref}, expected_server=SERVER)
            latencies.append(perf_counter_ns() - tick)
            ensure(result["status"] == "ok", "Missing or inconsistent MCP response")
            responses.append(result["data"])
        end = perf_counter_ns()
    done = perf_counter_ns()
    return (
        responses,
        protocol,
        {
            "startup": ready - start,
            "stdio": end - ready,
            "close": done - end,
            "stdio_calls": latencies,
        },
    )


def _local(replay, refs):
    replay.rewind()
    timings, results = [], []
    start = perf_counter_ns()
    for ref in refs:
        tick = perf_counter_ns()
        results.append(replay.next(ref))
        timings.append(perf_counter_ns() - tick)
    return results, {"direct": perf_counter_ns() - start, "direct_calls": timings}


def compare(replay, scope, *, child_first=False):
    ensure(version("mcp") == "2.1.1", "Expected mcp==2.1.1")
    refs = [token_hex(16) for _ in replay.plan]
    with TemporaryDirectory(prefix="order-audit-") as tmp:
        folder = Path(tmp).resolve()
        if not child_first:
            direct, a = _local(replay, refs)
        public, protocol, b = asyncio.run(_child(folder, scope, refs))
        if child_first:
            direct, a = _local(replay, refs)
        start = perf_counter_ns()
        redacted = read_evidence(folder, refs)
        remote = list(zip(public, redacted, strict=True))
        groups = check_steps(replay.plan, direct, remote, scope)
        report = summary(scope, groups, protocol)
        return report, {**a, **b, "check": perf_counter_ns() - start}
