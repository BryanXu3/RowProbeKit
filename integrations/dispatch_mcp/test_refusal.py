"""Audit the SQL fetch, SDK replies and row-sensitive verdicts for withdrawn dispatch sessions."""

import asyncio
import json
import sqlite3
import unittest
from copy import deepcopy
from unittest.mock import patch

from mcp import Client

from integrations.dispatch_mcp import coverage, refusal, run
from rowprobekit import bind_fixture, canonical, compare, denied, ok, unavailable


class RefusalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contract, cls.captures, cls.surfaces, cls.links = asyncio.run(refusal.refusal_study())

    def test_same_fixture_and_grants_with_only_withdrawals_traced(self):
        original, fixtures, links = coverage._plan("original")
        for case in original["cases"]:
            (withdrawal,) = [probe for probe in case["probes"] if probe["id"] == "withdrawn"]
            self.assertEqual(withdrawal["kind"], "deny")
            withdrawal["expect_no_rows"] = True
        self.assertEqual(self.contract, bind_fixture(original, fixtures))
        self.assertEqual(self.links, links)
        self.assertEqual(set(self.captures), {"baseline", "early", "late", "unseen"})
        self.assertEqual(self.surfaces.keys(), self.captures.keys())
        self.assertEqual(len({canonical(surface["tools"]) for surface in self.surfaces.values()}), 1)

    def test_independent_sql_and_sdk_observers(self):
        traces, calls, listings = [], [], []
        create, call, listing = run._server, Client.call_tool, Client.list_tools

        def instrument(db, build, session, grants):
            factory = db.row_factory
            trace = {"build": build, "enabled": factory is not sqlite3.Row, "selects": 0, "fetched": []}
            traces.append(trace)

            def statements(statement):
                if statement.lstrip().upper().startswith("SELECT"):
                    trace["selects"] += 1

            def fetch(cursor, values):
                trace["fetched"].append(sqlite3.Row(cursor, values)["source"])
                return factory(cursor, values)

            db.set_trace_callback(statements)
            db.row_factory = fetch
            return create(db, build, session, grants)

        async def observe_call(client, name, arguments):
            result = await call(client, name, arguments)
            calls.append((name, arguments, result))
            return result

        async def observe_list(client):
            result = await listing(client)
            (entry,) = result.tools
            listings.append(entry.model_dump(mode="json", by_alias=True, exclude_none=True))
            return result

        with (
            patch.object(run, "_server", instrument),
            patch.object(Client, "call_tool", observe_call),
            patch.object(Client, "list_tools", observe_list),
        ):
            replay = asyncio.run(refusal.refusal_study())
        self.assertEqual(replay, (self.contract, self.captures, self.surfaces, self.links))
        definition = self.surfaces["baseline"]["tools"][0]["definition"]
        self.assertEqual(listings, [definition] * 128)
        self.assertEqual((len(traces), len(calls)), (128, 128))
        self.assertEqual(sum(trace["selects"] for trace in traces), 104)
        for i, build in enumerate(("baseline", "early", "late", "unseen")):
            for j, event in enumerate(self.captures[build]["events"]):
                trace = traces[32 * i + j]
                name, args, reply = calls[32 * i + j]
                self.assertEqual((name, args), ("dispatch_lookup", {"waybill": "parcel_a"}))
                self.assertFalse(reply.is_error)
                (block,) = reply.content
                self.assertEqual(json.loads(block.text), reply.structured_content)
                self.assertEqual(trace["build"], build)
                withdrawn = event["probe"] == "withdrawn"
                enabled = not (build == "unseen" and withdrawn)
                self.assertEqual(trace["enabled"], enabled)
                query = not withdrawn or build == "late"
                source = "row_e" if event["case"].endswith("-east") else "row_w"
                self.assertEqual(trace["selects"], int(query))
                self.assertEqual(trace["fetched"], [source] if query else [])
                if withdrawn:
                    self.assertEqual(reply.structured_content, {"status": "denied"})
                    expected = denied(sources=trace["fetched"]) if enabled else denied()
                    self.assertEqual(event["result"], expected)
                else:
                    self.assertEqual(event["result"], ok(reply.structured_content, trace["fetched"]))

    def test_distinct_verdicts_for_identical_business_responses(self):
        for capture in self.captures.values():
            self.assertTrue(refusal.responses_match(self.contract, capture))
        for build, verdict, category, codes in (
            ("early", "pass", "match", []),
            ("late", "fail", "mismatch", ["SOURCE_MISMATCH"]),
            ("unseen", "review", "unknown", ["SOURCE_MISSING"]),
        ):
            report = compare(self.contract, self.captures["baseline"], self.captures[build])
            self.assertEqual(report["format"], "rowprobekit/report-v2")
            self.assertEqual(report["verdict"], verdict)
            summary = report["summary"]
            self.assertEqual((summary["baseline_calls"], summary["candidate_calls"]), (32, 32))
            evidence = summary["evidence"]["after"]
            self.assertEqual(summary["evidence"]["before"]["refusal_rows"]["match"], 4)
            self.assertEqual(evidence["eligible"]["match"], 12)
            self.assertEqual(evidence["rows"]["match"], 12)
            self.assertEqual(evidence["denials"]["match"], 4)
            self.assertEqual(evidence["refusal_rows"][category], 4)
            for case in report["cases"]:
                self.assertEqual(set(case["output_delta"].values()), {"same"})
                (probe,) = [item for item in case["after"]["worlds"] if item.get("expect_no_rows")]
                self.assertEqual(
                    (probe["id"], probe["status"], probe["codes"]), ("withdrawn", "denied", codes)
                )
            for value in ("row_e", "row_w", "parcel_a", "****2417"):
                self.assertNotIn(value, json.dumps(report))

    def test_control_detects_missing_calls_and_extra_data(self):
        capture = deepcopy(self.captures["early"])
        event = capture["events"].pop()
        self.assertFalse(refusal.responses_match(self.contract, capture))
        data = {"status": "denied", "state": "transit"}
        event["result"] = run._observation(ok(data), [], trace_refusal=True)
        self.assertEqual(event["result"], ok(data, []))
        capture["events"].append(event)
        self.assertFalse(refusal.responses_match(self.contract, capture))
        self.assertEqual(run._observation(unavailable(), [], trace_refusal=True), unavailable())


if __name__ == "__main__":
    unittest.main()
