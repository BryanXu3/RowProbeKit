# Run the same history search over local MCP sessions

[Trigger study](../README.md) · [Existing expense adapter](../../../integrations/history_mcp/run.py) · [Observed counts](results.json)

A complete search for this four-call expense history used **96 fresh MCP sessions and 196 tool calls**. A cap of six sequences still confirmed a minimum, but left another sequence unresolved. The cancellation check below measures what happened to the client when a search stopped early.

Run from this checkout with the [pinned Python MCP SDK](../../../integrations/mcp_sdk/requirements.txt) installed. The client and server communicate in memory. No listening port, remote endpoint or live account is involved.

```sh
python -I -B research/trigger_sets/mcp/run.py --check
python -I -B research/trigger_sets/mcp/run.py --max-sequences 4
python -I -B research/trigger_sets/mcp/run.py --max-sequences 6
python -I -B research/trigger_sets/mcp/run.py --outputs-only
```

With no flags the runner prints fresh results for all seven cases. `--check` compares them byte for byte. The recorded environment used CPython 3.12.14, MCP 2.1.1 and AnyIO 4.16.0. Only MCP is pinned by the project.

## Connect a read-only session factory

Run this example from the repository root with `PYTHONPATH=src python -B`. It uses a dedicated asyncio task so that the optional [cancellation wrapper](session.py) owns the cancellation it handles.

```python
import asyncio
from integrations.history_mcp.run import mcp_factory
from research.trigger_sets.mcp.session import close_before_cancel
from rowprobekit import HistoryTrial, trigger_sets_async
from rowprobekit.history_demo import expense_plan


async def main():
    path = ["north", "revoked", "north", "south"]
    trial = HistoryTrial(expense_plan() | {"paths": [path]})
    task = asyncio.create_task(
        trigger_sets_async(
            trial,
            path,
            close_before_cancel(mcp_factory("control")),
            close_before_cancel(mcp_factory("repeat")),
            before="control",
            after="repeat",
            max_sequences=7,
        )
    )
    result = await task
    assert result.complete
    assert result.minimal == (("north", "north", "south"),)
    print(result.calls, result.required)


asyncio.run(main())
```

Each zero-argument factory returns an async context manager. The harness enters it once per path, awaits the calls in order and exits before opening the next session. For your own synthetic fixture, provide the equivalent of `async with connect() as call`. Each entry must create fresh business state. Inside that context, `await call(request)` must produce the application's `ok`, `denied` or `unavailable` observation with any required logical origins.

The existing adapter sends only the reference argument through MCP. It checks the text and structured responses against each other and the server-side observation. The test harness supplies the synthetic permission context and correlates origins locally. Keep this independent evidence when adapting a tool whose visible values can collide.

## What the budget buys

| Run | Sessions | MCP calls | Tested | Unresolved | Result |
| --- | ---: | ---: | ---: | ---: | --- |
| Full `repeat` | 96 | 196 | 7/7 | 0 | Both preceding `north` calls are required. |
| Cap 4 | 72 | 124 | 4/7 | 3 | The original failure repeats. Minimality remains open. |
| Cap 6 | 88 | 172 | 6/7 | 1 | One minimum is proven. Common requirements remain open. |
| Reply-only `repeat` | 24 | 36 | No target | — | Same visible values hide the wrong origin. The gate passes. |
| Full `untraced` | 24 | 36 | No target | — | Missing required evidence sends the gate to review. |

The cap limits distinct endpoint sequences per sweep. The original plan, two builds, two passes, cold controls and the confirmation sweep all contribute calls. With cap 6 the untested `revoked north south` cannot be a proper subsequence of `north north south`, so the latter is already minimal. It could still hide another explanation. The complete run checks it and sees a pass.

The [runner](run.py) compares all five completed searches with independent direct Python sessions. Session boundaries, every request and observation, the original gate and all subset classifications agreed for 564 calls on each side. A test-only subclass delegates to the real SDK to count entries, tool listings, calls and exits. Every completed search listed tools once per session and closed each client. The comparison traces stay in memory.

## Cancel immediately after the first replay call

In a separate task, both runs complete 36 calls on the original plan. After SDK call 37 returns, the test cancels its own search task while still inside the first replay session. It yields to deliver the cancellation before handing the result back to the search.

| Session handling | Entries / exit attempts | Normal exit returns | Session property still readable | New pending tasks |
| --- | ---: | ---: | ---: | ---: |
| Existing factory | 25 / 25 | 24 | 1 | 0 |
| Wrapped factory | 25 / 25 | 25 | 0 | 0 |

Both tasks propagated `CancelledError`. In this environment the last unwrapped `Client.__aexit__` raised cancellation and the public `client.session` property still returned an object immediately afterward. The wrapper handles exactly one delivered cancellation inside the session body, clears that request with `Task.uncancel()`, lets the context exit normally, then re-raises the saved exception.

The runner counts a cleared property when reading it raises `RuntimeError`. It compares `asyncio.all_tasks()` before the search and one event-loop turn after its task finishes. Neither observation establishes a transport leak or a general SDK defect. This check covers one cancellation boundary on an in-process, read-only fixture. It makes no claim about cancellation during a pending tool call, entry, shutdown or repeated cancellation. Avoid this wrapper for transactional contexts where a normal exit could commit work.
