"""Verify the actual SDK boundary, per-attempt fetches and exported review."""

import asyncio
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from mcp import Client

from integrations.pickup_mcp import run
from integrations.pickup_mcp.__main__ import main
from rowprobekit import QueryExample, canonical, load, validate_review
from rowprobekit.query import pickup_fixture


class PickupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.calls, cls.listings = [], []
        original_call, original_list = Client.call_tool, Client.list_tools

        async def call(client, name, args):
            result = await original_call(client, name, args)
            cls.calls.append((name, args, result))
            return result

        async def listing(client):
            result = await original_list(client)
            (tool,) = result.tools
            cls.listings.append(tool.model_dump(mode="json", by_alias=True, exclude_none=True))
            return result

        with patch.object(Client, "call_tool", call), patch.object(Client, "list_tools", listing):
            cls.reviews = asyncio.run(run.experiment())

    def test_real_calls_share_one_declaration_and_ticket(self):
        self.assertEqual((len(self.listings), len(self.calls)), (84, 84))
        tool = self.listings[0]
        self.assertEqual(self.listings, [tool] * 84)
        self.assertEqual(set(tool["inputSchema"]["properties"]), {"ticket"})
        self.assertTrue(tool["annotations"]["readOnlyHint"])
        self.assertTrue(tool["outputSchema"])
        for i, (name, args, reply) in enumerate(self.calls):
            self.assertEqual((name, args), ("lookup", {"ticket": "Q3"}))
            self.assertFalse(reply.is_error)
            condition = i % 7
            data = {"status": "denied"} if condition == 6 else {"ready": condition == 5}
            self.assertEqual(reply.structured_content, data)
            if i < 4 * 14:
                (block,) = reply.content
                self.assertEqual(json.loads(block.text), data)
            else:
                self.assertEqual(reply.content, [])

    def test_full_replies_can_hide_overfetch_and_late_refusal(self):
        for name, verdict in (("control", "pass"), ("filter", "fail"), ("late", "fail")):
            receipt = self.reviews[name]
            self.assertEqual(receipt["verdict"], verdict)
            case = receipt["behavior"]["cases"][0]
            self.assertEqual(list(case["output_delta"].values()), ["same"] * 7)
            for world in case["after"]["worlds"]:
                denied = world["id"] == "revoked"
                extra = name == ("late" if denied else "filter")
                self.assertEqual(world["codes"], ["SOURCE_MISMATCH"] if extra else [])
                self.assertEqual(world["value"], "match")
                for row in world["fetches"]:
                    self.assertTrue(row["complete"])
                    self.assertEqual(
                        (row["matched"], row["other"], row["unknown"]), (int(not denied), int(extra), 0)
                    )
                    self.assertEqual(row["count"], int(not denied) + int(extra))

    def test_unavailable_replies_do_not_erase_fetch_evidence(self):
        for name, verdict, source in (
            ("exact_no_text", "review", "control"),
            ("filter_no_text", "fail", "filter"),
        ):
            receipt = self.reviews[name]
            self.assertEqual(receipt["verdict"], verdict)
            self.assertIn("EVIDENCE_INCOMPLETE", receipt["tools"][0]["codes"])
            worlds = receipt["behavior"]["cases"][0]["after"]["worlds"]
            known = self.reviews[source]["behavior"]["cases"][0]["after"]["worlds"]
            for actual, expected in zip(worlds, known, strict=True):
                self.assertEqual(actual["value"], "unknown")
                self.assertEqual(actual["codes"], ["UNAVAILABLE", *expected["codes"]])
                self.assertEqual(
                    actual["fetches"], [{**row, "status": "unavailable"} for row in expected["fetches"]]
                )

    def test_pinned_reviews_share_the_baseline_and_contain_no_raw_keys(self):
        approval = self.reviews["control"]["approval"]
        for receipt in self.reviews.values():
            validate_review(receipt)
            self.assertEqual(receipt["approval"], approval)
            self.assertEqual(receipt["candidate"]["tools"], approval["tools"])
            self.assertEqual(receipt["tools"][0]["grants"]["retained"], 1)
            self.assertEqual(receipt["behavior"]["format"], "rowprobekit/report-v3")
            self.assertEqual(receipt["behavior"]["summary"]["baseline_calls"], 14)
            for token in (b'"Q3"', b'"Q9"', b'"acct-a"', b'"original"', b'"twin"'):
                self.assertNotIn(token, canonical(receipt))

    def test_injected_query_receives_only_session_and_ticket_and_cannot_hide_a_payload(self):
        example = QueryExample(pickup_fixture(), method="exact")
        sessions = {}
        payload = {"status": "denied", "ready": True}

        def query(db, request):
            sessions[db] = request
            return example.candidate(db, request) if request["allowed"] else payload

        capture, _, _ = asyncio.run(run.collect(example.trial, "extra", query))
        self.assertEqual(len(sessions), 14)
        for request, event in zip(sessions.values(), capture["events"], strict=True):
            allowed = event["probe"] != "revoked"
            where = {"site": "north", "account": "acct-a", "ticket": "Q3"}
            self.assertEqual(request, {"allowed": allowed, "where": where})
            if not allowed:
                self.assertEqual(event["result"]["status"], "ok")
                self.assertEqual(event["result"]["data"], payload)

    def test_check_and_export_one_reproducible_review(self):
        with tempfile.TemporaryDirectory() as temp, redirect_stdout(io.StringIO()):
            path = Path(temp) / "review"
            main(["--check", "--out", str(path)])
            self.assertEqual(load(path / "review.json"), self.reviews["filter"])
            self.assertEqual(
                {p.name for p in path.iterdir()}, {"index.html", "review.json", "summary.md", "junit.xml"}
            )
            with (
                patch("integrations.pickup_mcp.__main__.experiment", return_value=self.reviews),
                redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                main(["--out", str(path), "--build", "late"])
            self.assertEqual(load(path / "review.json"), self.reviews["filter"])


if __name__ == "__main__":
    unittest.main()
