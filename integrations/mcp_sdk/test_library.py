"""Run explicitly with the optional mcp dependency installed."""

import asyncio
import json
import unittest
from unittest.mock import patch

from mcp import Client, MCPError
from mcp.server import MCPServer, Server
from mcp.types import Annotations, CallToolResult, ImageContent, ListToolsResult, TextContent, Tool

from integrations.mcp_sdk.library import CONTRACT, SERVER, WORLDS, library_server, run
from rowprobekit import capture, compare, ok, unavailable
from rowprobekit.mcp_sdk import adapt_result, call_tool


class LibraryTests(unittest.IsolatedAsyncioTestCase):
    async def test_regression_uses_twelve_real_calls_with_the_same_request(self):
        calls = []
        original = Client.call_tool

        async def observed(client, name, arguments):
            result = await original(client, name, arguments)
            calls.append((name, arguments, result.structured_content))
            return result

        with patch.object(Client, "call_tool", observed):
            report = await run()
        self.assertEqual(
            [(name, args) for name, args, _ in calls], [("renewal_status", {"loan_id": "L01"})] * 12
        )
        available = {"renewals_left": 1, "may_renew": True}
        exhausted = {"renewals_left": 0, "may_renew": False}
        self.assertEqual(
            [data for _, _, data in calls],
            [available, available, exhausted] * 2 + [available, exhausted, exhausted] * 2,
        )
        (case,) = report["cases"]
        self.assertEqual((report["verdict"], case["transition"]), ("fail", "regression"))
        self.assertEqual(
            case["after"]["findings"], [{"probe": "other-renewed", "code": "INVARIANT_CHANGED"}]
        )
        self.assertEqual(
            case["output_delta"], {"base": "same", "other-renewed": "changed", "target-renewed": "same"}
        )

    async def test_negative_control(self):
        report = await run(control=True)
        (case,) = report["cases"]
        self.assertEqual((report["verdict"], case["transition"]), ("pass", "stable"))
        self.assertEqual(report["summary"]["candidate_calls"], 6)
        self.assertEqual(report["summary"]["baseline_calls"], 6)

    async def test_tool_execution_error_does_not_count_as_a_denial(self):
        async with Client(library_server(WORLDS["base"], by_title=False)) as client:
            result = await client.call_tool("renewal_status", {"loan_id": "missing"})
        self.assertTrue(result.is_error)
        self.assertEqual(adapt_result(result, expected_server=SERVER), unavailable())

    async def test_missing_loan_requests_review_instead_of_passing(self):
        with patch.dict(WORLDS, {"other-renewed": ()}):
            report = await run()
        (case,) = report["cases"]
        self.assertEqual((report["verdict"], case["transition"]), ("review", "unresolved"))
        self.assertIn({"probe": "other-renewed", "code": "UNAVAILABLE"}, case["after"]["findings"])

    async def test_schema_error_raised_by_the_sdk_is_unavailable(self):
        async def list_tools(_ctx, _params):
            return ListToolsResult(
                tools=[
                    Tool(
                        name="lookup",
                        input_schema={"type": "object"},
                        output_schema={"type": "object", "required": ["status"]},
                    )
                ]
            )

        async def missing_status(_ctx, _params):
            return CallToolResult(structured_content={"left": 1}, content=[TextContent(text='{"left":1}')])

        server = Server(SERVER[0], version=SERVER[1], on_list_tools=list_tools, on_call_tool=missing_status)
        async with Client(server) as client:
            await client.list_tools()
            with self.assertRaises(RuntimeError):
                await client.call_tool("lookup", {})
            self.assertEqual(await call_tool(client, "lookup", {}, expected_server=SERVER), unavailable())

    async def test_call_errors_are_unavailable_but_cancellation_propagates(self):
        async with Client(library_server(WORLDS["base"], by_title=False)) as client:
            for error in (TimeoutError(), MCPError(-32603, "synthetic error")):
                with patch.object(Client, "call_tool", side_effect=error):
                    self.assertEqual(await call_tool(client, "lookup", {}), unavailable())
            with (
                patch.object(Client, "call_tool", side_effect=asyncio.CancelledError),
                self.assertRaises(asyncio.CancelledError),
            ):
                await call_tool(client, "lookup", {})

    async def test_conflicting_channels_survive_sdk_and_are_rejected(self):
        server = MCPServer(SERVER[0], version=SERVER[1], log_level="ERROR")

        @server.tool()
        async def inconsistent() -> CallToolResult:
            return CallToolResult(structured_content={"left": 1}, content=[TextContent(text='{"left": 0}')])

        async with Client(server) as client:
            result = await client.call_tool("inconsistent", {})
            self.assertFalse(result.is_error)
            self.assertEqual(result.structured_content, {"left": 1})
            self.assertEqual(json.loads(result.content[0].text), {"left": 0})
            self.assertEqual(
                await call_tool(client, "inconsistent", {}, expected_server=SERVER), unavailable()
            )


class AdapterTests(unittest.TestCase):
    def test_keys_may_be_reordered(self):
        result = CallToolResult(
            structured_content={"a": 1, "b": True},
            content=[TextContent(text='{"b": true, "a": 1}')],
        )
        self.assertEqual(adapt_result(result), ok({"a": 1, "b": True}))

    def test_ambiguous_or_unexpected_channels_are_unavailable(self):
        text = TextContent(text='{"left":1}')
        for blocks in (
            [],
            [text, text],
            [ImageContent(data="AA==", mime_type="image/png")],
            [TextContent(text='{"left":true}')],
            [TextContent(text='{"left":1.0}')],
            [TextContent(text='{"left":0,"left":1}')],
            [TextContent(text="not JSON")],
            [TextContent(text=text.text, meta={"note": "extra"})],
            [TextContent(text=text.text, annotations=Annotations(priority=0.5))],
        ):
            with self.subTest(blocks=blocks):
                result = CallToolResult(structured_content={"left": 1}, content=blocks)
                self.assertEqual(adapt_result(result), unavailable())
        for result in (
            CallToolResult(content=[text]),
            CallToolResult(structured_content={"left": 1}, content=[text], is_error=True),
            CallToolResult(structured_content={"left": 1}, content=[text], meta={"note": "extra"}),
            CallToolResult(structured_content={"left": 1}, content=[text], result_type="input_required"),
        ):
            with self.subTest(result=result):
                self.assertEqual(adapt_result(result), unavailable())

    def test_only_configured_server_metadata_and_known_fields_are_accepted(self):
        text = TextContent(text='{"left":1}')
        meta = {"io.modelcontextprotocol/serverInfo": {"name": SERVER[0], "version": SERVER[1]}}
        result = CallToolResult(structured_content={"left": 1}, content=[text], meta=meta)
        self.assertEqual(adapt_result(result, expected_server=SERVER), ok({"left": 1}))
        self.assertEqual(adapt_result(result), unavailable())
        self.assertEqual(adapt_result(result, expected_server=("Library", "2.0")), unavailable())
        for update in (
            {"meta": {**meta, "note": "extra"}},
            {"unexpected": "extra"},
            {"content": [text.model_copy(update={"unexpected": "extra"})]},
        ):
            with self.subTest(update=update):
                changed = result.model_copy(update=update)
                self.assertEqual(adapt_result(changed, expected_server=SERVER), unavailable())

    def test_extra_business_fields_reach_the_core_but_not_the_report(self):
        def observe(_case, probe, _tool, _args):
            used = WORLDS[probe][0].renewals_used
            return {"renewals_left": 2 - used, "may_renew": used < 2}

        def extra(*args):
            data = {**observe(*args), "note": "synthetic-label"}
            return adapt_result(
                CallToolResult(structured_content=data, content=[TextContent(text=json.dumps(data))])
            )

        before = capture(CONTRACT, "clean", lambda *args: ok(observe(*args)))
        after = capture(CONTRACT, "extra", extra)
        report = compare(CONTRACT, before, after)
        self.assertEqual(report["verdict"], "fail")
        self.assertIn({"probe": "base", "code": "EXTRA_FIELDS"}, report["cases"][0]["after"]["findings"])
        self.assertNotIn("synthetic-label", json.dumps(report))


if __name__ == "__main__":
    unittest.main()
