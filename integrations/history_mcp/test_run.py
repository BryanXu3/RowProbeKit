"""核对真实 SDK 调用、独立会话、业务结果和逐次旁路证据。"""

import asyncio
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from mcp import Client
from mcp.types import TextContent

from integrations.history_mcp import run
from integrations.history_mcp.__main__ import main
from rowprobekit import HistoryTrial, canonical, denied, load, ok, unavailable
from rowprobekit.history_demo import METHODS, expense_factory, expense_plan

REQUESTS = {step["id"]: step["request"] for step in expense_plan()["steps"]}
POSTED = {"state": "posted", "total": 4200}


class HistoryMCPTests(unittest.TestCase):
    def test_check_uses_fresh_sessions_and_only_ref_crosses_mcp(self):
        servers, clients, sequences = set(), [], []
        original_list, original_call = Client.list_tools, Client.call_tool

        def connect(server, **kwargs):
            servers.add(server)
            return Client(server, **kwargs)

        async def listing(client):
            clients.append(client)
            sequences.append([])
            result = await original_list(client)
            (tool,) = result.tools
            self.assertEqual(set(tool.input_schema["properties"]), {"ref"})
            self.assertTrue(tool.annotations.read_only_hint)
            self.assertFalse(tool.annotations.open_world_hint)
            return result

        async def call(client, name, args):
            self.assertIs(client, clients[-1])
            self.assertEqual(name, "lookup")
            self.assertEqual(set(args), {"ref"})
            sequences[-1].append(args["ref"])
            reply = await original_call(client, name, args)
            self.assertFalse(reply.is_error)
            (block,) = reply.content
            business = reply.structured_content
            self.assertEqual(json.loads(block.text), business)
            self.assertIn(
                business,
                (denied(), ok(POSTED), ok({"state": "posted"}), ok({"state": "pending", "total": 1280})),
            )
            return reply

        with (
            patch.object(run, "Client", connect),
            patch.object(Client, "list_tools", listing),
            patch.object(Client, "call_tool", call),
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(main(["--check"]), 0)
        singles = [["R17"]] * 4 + [["R23"]]
        warm = [["R17"] * n for n in (2, 2, 2, 2, 3, 2)]
        self.assertEqual(sequences, (singles + warm) * 14)
        self.assertEqual((len(servers), len({id(c) for c in clients})), (154, 154))
        self.assertEqual(sum(map(len, sequences)), 252)
        self.assertIn("154 个会话，252 次 MCP 调用", output.getvalue())

    def test_complete_async_reports_match_synchronous_comparisons(self):
        trial = HistoryTrial(expense_plan())
        original = Client.call_tool
        calls = 0

        async def count(client, name, args):
            nonlocal calls
            calls += 1
            return await original(client, name, args)

        for method in METHODS:
            with self.subTest(method=method), patch.object(Client, "call_tool", count):
                calls = 0
                report = asyncio.run(run.compare_method(method))
                self.assertEqual(calls, 72)
                expected = trial.compare(
                    expense_factory("control"), expense_factory(method), before="control", after=method
                )
                self.assertEqual(canonical(report), canonical(expected))
                for side in ("before", "after"):
                    self.assertEqual(report["summary"][side]["calls"], 36)
                    self.assertEqual(report["summary"][side]["cold"]["pass"], 5)

    def test_cli_refuses_export_when_reports_disagree(self):
        # 两份报告都判定通过，但对照版本标签不同，仍须中止导出。
        other = HistoryTrial(expense_plan()).compare(
            expense_factory("control"), expense_factory("safe"), before="another", after="safe"
        )
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(HistoryTrial, "compare", return_value=other),
            redirect_stderr(io.StringIO()),
        ):
            out = Path(tmp) / "report"
            self.assertEqual(main(["--method", "safe", "--out", str(out)]), 2)
            self.assertFalse(out.exists())

    def test_cli_exports_public_reports_with_candidate_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            for method, code in (("shared", 1), ("safe", 0), ("untraced", 3)):
                with self.subTest(method=method), redirect_stdout(io.StringIO()) as output:
                    out = Path(tmp) / method
                    args = [] if method == "shared" else ["--method", method]
                    self.assertEqual(main([*args, "--out", str(out)]), code)
                    self.assertIn("72 次 MCP 调用", output.getvalue())
                    self.assertEqual(
                        {path.name for path in out.iterdir()},
                        {"history.json", "index.html", "junit.xml", "summary.md"},
                    )
                    report = load(out / "history.json")
                    self.assertEqual(report["after"], method)
                    self.assertEqual(report["verdict"], {0: "pass", 1: "fail", 3: "review"}[code])
                    for token in (b'"n17"', b'"s17"', b'"R17"', b'"R23"', b'"total"', b":4200"):
                        self.assertNotIn(token, canonical(report))
            blocked = Path(tmp) / "file"
            blocked.write_text("keep")
            with redirect_stderr(io.StringIO()):
                self.assertEqual(main(["--method", "safe", "--out", str(blocked)]), 2)
            self.assertEqual(blocked.read_text(), "keep")

    def test_history_and_source_are_scoped_to_each_sequence(self):
        async def replay(method, *path):
            async with run.mcp_factory(method)() as call:
                return [await call(REQUESTS[name]) for name in path]

        north, south = ok(POSTED, ["n17"]), ok(POSTED, ["s17"])
        limited = ok({"state": "posted"}, ["n17"])
        self.assertEqual(asyncio.run(replay("shared", "north", "south")), [north, north])
        self.assertEqual(asyncio.run(replay("shared", "south")), [south])
        self.assertEqual(asyncio.run(replay("projection", "limited", "north")), [limited, limited])
        self.assertEqual(asyncio.run(replay("projection", "north", "limited")), [north, north])
        self.assertEqual(asyncio.run(replay("late", "north", "revoked")), [north, north])
        self.assertEqual(asyncio.run(replay("safe", "north", "revoked")), [north, denied()])
        self.assertEqual(asyncio.run(replay("repeat", "north", "south")), [north, south])
        self.assertEqual(asyncio.run(replay("repeat", "north", "north", "south")), [north] * 3)
        self.assertEqual(asyncio.run(replay("untraced", "north", "north")), [north, ok(POSTED)])

    def test_missing_conflicting_or_stale_evidence_is_unavailable(self):
        original = Client.call_tool
        faults = iter(("good", "no_text", "disagree", "stale", "no_step", "wrong_ref", "good"))
        saved = []

        async def damaged(client, name, args):
            fault = next(faults)
            if fault == "no_step":
                return saved[0]
            if fault == "wrong_ref":
                args = {"ref": "R23"}
            result = await original(client, name, args)
            if fault == "no_text":
                return result.model_copy(update={"content": []})
            if fault == "disagree":
                return result.model_copy(update={"content": [TextContent(text=json.dumps(denied()))]})
            if fault == "stale":
                return saved[0]
            saved.append(result)
            return result

        async def replay():
            async with run.mcp_factory("safe")() as call:
                path = ("north", "north", "north", "revoked", "north", "north", "south")
                return [await call(REQUESTS[name]) for name in path]

        with patch.object(Client, "call_tool", damaged):
            results = asyncio.run(replay())
        self.assertEqual(results, [ok(POSTED, ["n17"]), *[unavailable()] * 5, ok(POSTED, ["s17"])])

    def test_tool_error_is_not_a_refusal(self):
        async def replay():
            async with run.session(lambda: lambda request: unavailable()) as call:
                return await call(REQUESTS["revoked"])

        self.assertEqual(asyncio.run(replay()), unavailable())


if __name__ == "__main__":
    unittest.main()
