"""端到端实测一次，另用小型内存函数检查坏回复和来源关联。"""

import asyncio
import io
import json
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch
from weakref import WeakValueDictionary

from mcp import Client
from mcp.types import TextContent

from integrations.oscar_mcp import __main__ as cli
from integrations.oscar_mcp import run
from integrations.oscar_orders import adapter, business
from integrations.oscar_orders.shop import Shop
from rowprobekit import canonical, denied, load, ok, unavailable


async def inline(function, *args):
    """只给无数据库的测试替身使用。"""
    return function(*args)


class OscarMCPTests(unittest.TestCase):
    def test_live_check_counts_real_sessions_and_closes_the_single_database(self):
        open_shop, lookup = business.Sample.open, Shop.lookup
        list_tools, call_tool = Client.list_tools, Client.call_tool
        opened, sessions, clients = [], [], WeakValueDictionary()
        worker = None

        def open_once(sample):
            nonlocal worker
            self.assertFalse(opened)
            worker = threading.current_thread()
            self.assertIsNot(worker, threading.main_thread())
            shop = open_shop(sample)
            from django.db import connections

            connection = connections["default"]
            self.assertEqual(connection.settings_dict["NAME"], ":memory:")
            with connection.cursor() as cursor:
                self.assertEqual(cursor.execute("PRAGMA query_only").fetchone(), (1,))
            opened.append((shop, connection))
            return shop

        def read(shop, buyer, rank):
            self.assertIs(threading.current_thread(), worker)
            return lookup(shop, buyer, rank)

        async def listing(client):
            self.assertNotIn(id(client), clients)
            clients[id(client)] = client
            sessions.append([])
            result = await list_tools(client)
            (tool,) = result.tools
            self.assertEqual(set(tool.input_schema["properties"]), {"rank"})
            self.assertEqual(set(tool.output_schema["properties"]), {"status", "data"})
            return result

        async def call(client, name, args):
            self.assertIs(clients[id(client)], client)
            self.assertEqual(name, "amount")
            self.assertEqual(set(args), {"rank"})
            sessions[-1].append(args["rank"])
            reply = await call_tool(client, name, args)
            self.assertFalse(reply.is_error)
            (block,) = reply.content
            public = reply.structured_content
            self.assertEqual(canonical(json.loads(block.text)), canonical(public))
            if public != denied():
                self.assertEqual(public, ok({"pence": public["data"]["pence"]}))
                self.assertIs(type(public["data"]["pence"]), int)
            return reply

        with (
            patch.object(business.Sample, "open", open_once),
            patch.object(Shop, "lookup", read),
            patch.object(Client, "list_tools", listing),
            patch.object(Client, "call_tool", call),
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(cli.main(["--check"]), 0)
        self.assertIn("1260 个会话", output.getvalue())
        self.assertIn("1980 次调用", output.getvalue())
        ((shop, connection),) = opened
        self.assertEqual((shop.lookups, shop.selects), (2664, 2664))
        self.assertIsNone(connection.connection)
        self.assertFalse(worker.is_alive())

        singles = [[rank] for rank in (1, 1, 2, 2, 1, 1, 2, 2)]
        warm = [[1, 1], [1, 2], [2, 2], [2, 2], [2, 2, 2], [1, 1, 1]]
        self.assertEqual(sessions, (singles + warm) * (2 * 15 * 3))
        summary = load(cli.RESULTS)
        self.assertEqual(set(summary["groups"]), {"regular", "matched", "rotated"})
        for versions in summary["groups"].values():
            self.assertEqual(set(versions), {"reference", *business.CODES})
            for row in versions.values():
                self.assertEqual((row["sessions"], row["mcp_calls"], row["direct_calls"]), (28, 44, 44))
                self.assertEqual(row["mcp_selects"], row["direct_selects"])
                self.assertEqual((row["mcp_unavailable"], row["direct_unavailable"]), (0, 0))
            for key in ("changed", "wrong_source", "missing_source"):
                self.assertEqual(versions["reference"][key], 0)
        self.assertEqual(summary["totals"]["same_reply_wrong_source"], 6)

    def test_bad_or_missing_wire_evidence_is_not_denial_or_missing_source(self):
        original = Client.call_tool
        actions = ("good", "extra", "wrong_rank", "no_step", "no_text", "conflict", "replaced", "good")
        pending = iter(actions)
        saved = []
        request = {"buyer": "first", "scope": "full", "rank": 1}

        async def altered(client, name, args):
            action = next(pending)
            if action == "no_step":
                return saved[0]
            if action == "extra":
                args = {**args, "buyer": "second", "scope": "blocked"}
            if action == "wrong_rank":
                args = {"rank": 2}
            result = await original(client, name, args)
            if action == "no_text":
                return result.model_copy(update={"content": []})
            if action in ("conflict", "replaced"):
                changes = {"content": [TextContent(text=json.dumps(denied()))]}
                if action == "replaced":
                    changes["structured_content"] = denied()
                return result.model_copy(update=changes)
            saved.append(result)
            return result

        async def replay():
            factory = adapter.adapt(lambda: lambda req: ("ok", 10, req["buyer"]))
            async with run.session(factory, inline, run.Meter(), set()) as call:
                return [await call(request) for _ in actions]

        with patch.object(Client, "call_tool", altered):
            results = asyncio.run(replay())
        observed = ok({"pence": 10}, ["first"])
        self.assertEqual(results, [observed, *[unavailable()] * 6, observed])

    def test_same_amount_distinct_origins_missing_source_and_denied(self):
        def read(req):
            if req["scope"] == "blocked":
                return "denied", None, None
            if req["buyer"] == "offline":
                return "unavailable", None, None
            return "ok", 10, req["buyer"] if req["rank"] == 1 else None

        async def replay():
            async with run.session(adapter.adapt(lambda: read), inline, run.Meter(), set()) as call:
                return [
                    await call({"buyer": buyer, "scope": scope, "rank": rank})
                    for buyer, scope, rank in (
                        ("first", "full", 1),
                        ("second", "full", 1),
                        ("second", "full", 2),
                        ("second", "blocked", 1),
                        ("offline", "full", 1),
                    )
                ]

        data = {"pence": 10}
        self.assertEqual(
            asyncio.run(replay()),
            [ok(data, ["first"]), ok(data, ["second"]), ok(data), denied(), unavailable()],
        )

    def test_same_amount_source_drift_in_direct_comparison_is_rejected(self):
        class LocalShop:
            lookups = selects = 0

            def lookup(self, buyer, rank):
                self.lookups += 1
                self.selects += 1
                return f"{buyer}{rank}", 10

        pair = [
            [{"buyer": buyer, "order": f"{buyer}{rank}", "pence": 10} for rank in (1, 2)]
            for buyer in ("first", "second")
        ]
        trial = adapter.make_trial(pair)
        capture = business.capture

        def drift(*args):
            log, stats = capture(*args)
            log["runs"][0]["results"][0]["sources"] = ["different"]
            return log, stats

        with patch.object(business, "capture", drift), self.assertRaisesRegex(ValueError, "逐步观测"):
            asyncio.run(run._compare(trial, "reference", LocalShop(), inline, set()))

    def test_cli_rejects_summary_drift(self):
        summary = load(cli.RESULTS)
        summary["groups"]["matched"]["reference"]["mcp_selects"] += 1
        with patch.object(cli, "experiment", return_value=summary), redirect_stderr(io.StringIO()) as error:
            self.assertEqual(cli.main(["--check"]), 2)
        self.assertIn("实测摘要与包内结果不符", error.getvalue())


if __name__ == "__main__":
    unittest.main()
