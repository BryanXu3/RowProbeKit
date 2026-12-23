# A library loan check over MCP

Can a renewal on another copy of the same book change the answer for my loan?

The tool `renewal_status({"loan_id": "L01"})` reports how many renewals remain and whether another renewal is allowed. Each loan permits two renewals. The reference implementation counts renewals on the requested loan. The candidate deliberately groups by book title, combining two independent loans. Both implementations give the right answer on the original records.

## Run from the repository root

Use Python 3.11+ with the optional [MCP Python SDK 2.1.1](https://pypi.org/project/mcp/2.1.1/). In a fresh virtual environment, run `python -m pip install '.[mcp]'` from the checkout. For an existing RowProbeKit wheel installation, add the SDK with `python -m pip install 'mcp==2.1.1'`.

The [adapter](../../src/rowprobekit/mcp_sdk.py) ships in the wheel. The library fixture, example CLI and tests live in this repository. Once dependencies are installed, the commands below run offline.

```sh
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src
out="$(mktemp -d)"
echo "$out"
python -m unittest discover -s integrations/mcp_sdk -p 'test_*.py' -v
python -m integrations.mcp_sdk --control --out "$out/control"
python -m integrations.mcp_sdk --out "$out/regression"
```

The control runs the correct implementation on both sides and should exit **0**. The last command intentionally exits **1** after writing the regression report. Open `index.html` in either output directory or inspect `report.json` and `junit.xml`. Exit **2** means an input, fixture or output error. Exit **3** requests review of incomplete evidence. An intact three-file report from the current templates can be refreshed in place. Conflicting or edited files cause exit 2. Use fresh output paths to keep earlier runs.

## What changed

Observed with Python 3.12.14, SDK 2.1.1 and negotiated MCP version `2026-07-28`. Both loans refer to the same title. Each cell in the last two columns shows `renewals_left` and `may_renew`.

| World | L01 used | L02 used | Per loan | Per title |
| --- | ---: | ---: | --- | --- |
| `base` | 1 | 0 | 1, true | 1, true |
| `other-renewed` | 1 | 1 | 1, true | **0, false** |
| `target-renewed` | 2 | 0 | 0, false | 0, false |

The candidate failed only `other-renewed` with `INVARIANT_CHANGED`. Changing L01 itself confirmed that the tool could respond correctly to a relevant change. The negative control passed all three worlds.

[The fixture](library.py) creates a fresh [in-process client and server](https://py.sdk.modelcontextprotocol.io/client/#what-you-can-pass-to-client) for each observation. It calls `tools/list`, checks that the protocol version and full tool definition stay the same, then calls `tools/call` with identical arguments. Each comparison makes 12 tool calls across two builds, three worlds and two passes. Only the immutable synthetic records and the aggregation logic vary. The CLI writes the comparison report and keeps raw observations in memory.

## Reuse the adapter in an installed application

Import `rowprobekit.mcp_sdk` explicitly. Importing the base `rowprobekit` package alone requires only the standard library. The following helper accepts a contract and a function that creates a fresh in-memory SDK server for each test case and probe. Configure the server name and version from trusted fixture settings.

```python
from mcp import Client
from rowprobekit import capture_async
from rowprobekit.mcp_sdk import call_tool


async def capture_build(contract, build, make_server, expected_server):
    async def observe(case_id, probe_id, tool, args):
        server = make_server(case_id, probe_id)
        async with Client(server, read_timeout_seconds=5, input_required_max_rounds=0) as client:
            return await call_tool(client, tool, args, expected_server=expected_server)

    return await capture_async(contract, build, observe)
```

Use `expected_server=("Library", "1.0")` for this example. Pass the two captures to `rowprobekit.compare` with the same contract. If your application already calls the SDK, use `rowprobekit.mcp_sdk.adapt_result(result, expected_server=...)` on its typed `CallToolResult` to avoid a second call.

## What counts as evidence

This adapter accepts a narrower set of responses than the [MCP tools specification](https://modelcontextprotocol.io/specification/2026-07-28/server/tools#structured-content).

- Both a structured object and one JSON text block must be present. They must agree under RowProbeKit's type-sensitive JSON rules. Duplicate keys, floats, extra blocks, block annotations and unrecognized metadata make the observation unavailable. When configured, the only accepted result metadata is the exact expected `io.modelcontextprotocol/serverInfo` object. Omit `expected_server` for results with no metadata.
- Every business field present in both channels reaches the comparison. A mirrored extra field therefore fails the contract. Inconsistent channels, SDK tool errors and unsupported responses yield `unavailable()`. The adapter never infers a policy denial.
- During `client.call_tool`, the wrapper also maps MCP errors, timeouts, SDK validation errors and runtime errors to `unavailable()`. SDK 2.1.1 uses runtime errors for output schema mismatches. Cancellation propagates. The caller manages connection setup, timeouts and teardown.
- The observed boundary is the decoded SDK result. This example does not audit raw frames, fields discarded by the SDK, separate notifications, or which rows the implementation read. It has no independent source instrumentation, LLM, remote transport or production dataset. The injected bug demonstrates one data dependency under these fixtures.
