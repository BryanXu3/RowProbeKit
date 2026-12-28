"""Measure the existing in-process MCP adapter on a bounded history search."""

import argparse
import asyncio
import json
import sys
from collections import Counter
from contextlib import asynccontextmanager
from functools import partial
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))

from research.trigger_sets.mcp.session import close_before_cancel
from rowprobekit import HistoryTrial, canonical, trigger_sets, trigger_sets_async
from rowprobekit.history_demo import expense_factory, expense_plan

HERE = Path(__file__).resolve().parent
PATH = ("north", "revoked", "north", "south")
TRIAL = HistoryTrial(expense_plan() | {"paths": [list(PATH)]})


def check(ok, message):
    if not ok:
        raise ValueError(message)


def direct(method, sessions):
    """Capture a private comparison trace independent of the SDK."""

    def start():
        handler = expense_factory(method)()
        events = []
        sessions.append((method, events))

        def read(request):
            result = handler(request)
            events.append((canonical(request), canonical(result)))
            return result

        return read

    return start


def measured_client(client, meter):
    """Test-only instrumentation. Every operation delegates to the installed SDK."""

    class Measured(client):
        async def __aenter__(self):
            check(meter["opened"] == meter["exit_returns"], "Overlapping clients")
            active = await super().__aenter__()
            meter["opened"] += 1
            return active

        async def __aexit__(self, *args):
            meter["exits"] += 1
            try:
                result = await super().__aexit__(*args)
                meter["exit_returns"] += 1
                return result
            finally:
                try:
                    _ = self.session
                except RuntimeError:
                    meter["session_cleared"] += 1

        async def list_tools(self, *args, **kwargs):
            result = await super().list_tools(*args, **kwargs)
            meter["listings"] += 1
            return result

        async def call_tool(self, *args, **kwargs):
            result = await super().call_tool(*args, **kwargs)
            meter["calls"] += 1
            return result

    return Measured


async def measure(method="repeat", *, max_sequences=128, outputs_only=False, cancel=False, guarded=True):
    from integrations.history_mcp import run as sdk

    prior_tasks = asyncio.all_tasks()
    meter, sessions, definitions = Counter(), [], set()
    options = {
        "before": "control",
        "after": method,
        "max_sequences": max_sequences,
        "outputs_only": outputs_only,
    }

    @asynccontextmanager
    async def open_session(build):
        events = []
        sessions.append((build, events))
        connect = sdk.mcp_factory(build, definitions=definitions)
        if guarded:
            connect = close_before_cancel(connect)
        async with connect() as call:

            async def observe(request):
                result = await call(request)
                events.append((canonical(request), canonical(result)))
                if cancel and meter["calls"] == 4 * TRIAL.calls_per_pass + 1:
                    # Cancel this separate search task after the first actual replay lookup.
                    asyncio.current_task().cancel()
                    await asyncio.sleep(0)
                return result

            yield observe

    with patch.object(sdk, "Client", measured_client(sdk.Client, meter)):
        task = asyncio.create_task(
            trigger_sets_async(
                TRIAL, PATH, partial(open_session, "control"), partial(open_session, method), **options
            )
        )
        try:
            actual = await task
        except asyncio.CancelledError:
            if not cancel:
                raise
    check(task.cancelled() == cancel, "Cancellation did not propagate")
    await asyncio.sleep(0)
    meter["pending_tasks"] = len(asyncio.all_tasks() - prior_tasks)
    meter["session_visible"] = meter["exits"] - meter["session_cleared"]
    check(meter["opened"] == meter["exits"] == meter["listings"] == len(sessions), "Session mismatch")
    if guarded:
        check(
            meter["opened"] == meter["exit_returns"] == meter["session_cleared"],
            "Client cleanup incomplete",
        )
        check(not meter["pending_tasks"], "Pending tasks after teardown")
    check(meter["calls"] == sum(len(events) for _, events in sessions), "Tool count mismatch")
    check(len(definitions) == 1, "Protocol or tool declaration changed")
    if cancel:
        check(meter["calls"] == 4 * TRIAL.calls_per_pass + 1, "Unexpected cancellation point")
        return {**meter, "cancelled": True}

    baseline = []
    expected = trigger_sets(TRIAL, PATH, direct("control", baseline), direct(method, baseline), **options)
    check(actual == expected and sessions == baseline, "Direct and MCP sessions or results differ")
    check(expected.calls == meter["calls"], "Unexpected direct call count")
    return {
        **meter,
        "direct_calls": expected.calls,
        "max_sequences": max_sequences,
        "outputs_only": outputs_only,
        "verdict": actual.report["verdict"],
        "reason": actual.reason,
        "tested": actual.tested,
        "total": actual.total,
        "unknown": actual.unknown,
        "minimal": list(map(list, actual.minimal)),
        "required": None if actual.required is None else list(actual.required),
    }


async def experiment():
    return {
        "format": "rowprobekit/trigger-mcp-v1",
        "mcp": version("mcp"),
        "path": list(PATH),
        "repeat": await measure(),
        "budget_4": await measure(max_sequences=4),
        "budget_6": await measure(max_sequences=6),
        "reply_only": await measure(outputs_only=True),
        "untraced": await measure("untraced"),
        "plain_cancel": await measure(cancel=True, guarded=False),
        "guarded_cancel": await measure(cancel=True),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--check", action="store_true", help="repeat all cases and compare results.json")
    parser.add_argument("--max-sequences", type=int, help="run just the repeat fixture with a 1–128 cap")
    parser.add_argument("--outputs-only", action="store_true", help="run just the reply-only comparison")
    args = parser.parse_args()
    single = args.outputs_only or args.max_sequences is not None
    if args.check and single:
        parser.error("Use --check alone")
    if args.max_sequences is not None and not 1 <= args.max_sequences <= 128:
        parser.error("Select 1 to 128 sequences")
    pin = (HERE.parents[2] / "integrations" / "mcp_sdk" / "requirements.txt").read_text().strip()
    try:
        if "mcp==" + version("mcp") != pin:
            parser.error(f"This optional replay requires {pin}")
    except PackageNotFoundError:
        parser.error(f"This optional replay requires {pin}")
    experiment_run = (
        measure(max_sequences=args.max_sequences or 128, outputs_only=args.outputs_only)
        if single
        else experiment()
    )
    result = asyncio.run(experiment_run)
    content = json.dumps(result, indent=2) + "\n"
    if args.check:
        if (HERE / "results.json").read_bytes() != content.encode("utf-8"):
            raise SystemExit("MCP results differ from recomputation")
        print("MCP sessions, calls, evidence, direct comparisons and cancellation all match.")
    else:
        print(content, end="")


if __name__ == "__main__":
    main()
