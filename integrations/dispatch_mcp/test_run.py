"""Verify the observed SDK traffic and each independent dimension of the dispatch example."""

import asyncio
import io
import json
import sqlite3
import unittest
from collections import Counter
from contextlib import closing, redirect_stdout
from unittest.mock import patch

from mcp import Client
from mcp.types import CallToolResult, TextContent

from integrations.dispatch_mcp import run
from rowprobekit import InputError, bind_fixture, canonical, compare, denied, ok, unavailable, validate
from rowprobekit.mcp_sdk import adapt_result
from rowprobekit.spec import valid_id

EXPECTED = {
    "baseline": ("pass", {}),
    "compatible": ("pass", {}),
    "hidden": ("fail", {"SOURCE_MISMATCH": 12}),
    "plaintext": ("fail", {"VALUE_MISMATCH": 6}),
    "revoked": ("fail", {"DENIAL_NOT_ENFORCED": 4}),
    "declaration": ("pass", {}),
    "expanded": ("pass", {}),
    "incomplete": ("review", {"UNAVAILABLE": 1}),
    "reduced": ("pass", {}),
}


class DispatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contract, cls.captures, cls.surfaces = asyncio.run(run.generate())

    def test_replay_is_identical_and_observes_every_call(self):
        calls, listings = [], []
        call, listing = Client.call_tool, Client.list_tools

        async def observe_call(client, name, arguments):
            result = await call(client, name, arguments)
            calls.append((name, arguments, result))
            return result

        async def observe_list(client):
            response = await listing(client)
            (tool,) = response.tools
            listings.append(tool.model_dump(mode="json", by_alias=True, exclude_none=True))
            return response

        with (
            patch.object(Client, "call_tool", observe_call),
            patch.object(Client, "list_tools", observe_list),
        ):
            second = asyncio.run(run.generate())
        self.assertEqual(canonical(list(second)), canonical([self.contract, self.captures, self.surfaces]))
        self.assertEqual((len(calls), len(listings)), (288, 288))
        missing = 0
        for i, build in enumerate(run.SCENARIOS):
            (tool,) = self.surfaces[build]["tools"]
            self.assertEqual(listings[32 * i : 32 * (i + 1)], [tool["definition"]] * 32)
            for j, event in enumerate(self.captures[build]["events"]):
                name, args, result = calls[32 * i + j]
                self.assertEqual((name, args), ("dispatch_lookup", {"waybill": "parcel_a"}))
                self.assertFalse(result.is_error)
                if result.content:
                    (block,) = result.content
                    self.assertEqual(json.loads(block.text), result.structured_content)
                else:
                    missing += 1
                    self.assertEqual(
                        (build, event["case"], event["probe"]), ("incomplete", "routing-west", "withdrawn")
                    )
                    self.assertEqual(result.structured_content, {"status": "denied"})
                    self.assertEqual(event["result"], unavailable())
        self.assertEqual(missing, 2)

    def test_behavior_and_public_summaries(self):
        self.assertEqual(self.captures.keys(), EXPECTED.keys())
        self.assertEqual(self.surfaces.keys(), EXPECTED.keys())
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            run.main()
        public = {row["build"]: row for row in map(json.loads, stdout.getvalue().splitlines())}
        self.assertEqual(public.keys(), EXPECTED.keys())
        reports = []
        for build, (verdict, codes) in EXPECTED.items():
            self.assertEqual((public[build]["behavior"], public[build]["findings"]), (verdict, codes))
            if build == "baseline":
                continue
            doc = compare(self.contract, self.captures["baseline"], self.captures[build])
            reports.append(doc)
            self.assertEqual(doc["verdict"], verdict)
            self.assertEqual(doc["summary"]["candidate_calls"], 32)
            self.assertEqual(doc["summary"]["expected_calls_per_build"], 32)
            self.assertEqual(
                Counter(f["code"] for c in doc["cases"] for f in c["after"]["findings"]), codes
            )
            if build == "hidden":
                for case in doc["cases"]:
                    self.assertEqual(set(case["output_delta"].values()), {"same"})
                self.assertEqual(doc["summary"]["evidence"]["after"]["eligible"]["match"], 12)
        exported = canonical([reports, public, self.surfaces]).decode()
        for token in ("demo_e_2417", "demo_w_2417", "****2417", "parcel_a", "row_e", "row_w"):
            self.assertNotIn(token, exported)

    def test_roles_rows_denials_and_plaintext(self):
        self.assertEqual(
            {c["id"] for c in self.contract["cases"]},
            {"support-east", "support-west", "routing-east", "routing-west"},
        )
        digest = validate(self.contract)
        for build, capture in self.captures.items():
            self.assertEqual((capture["build"], capture["contract_sha256"]), (build, digest))
            for event in capture["events"]:
                role, region = event["case"].split("-")
                probe, result = event["probe"], event["result"]
                if probe == "withdrawn" and build != "revoked":
                    missing = build == "incomplete" and event["case"] == "routing-west"
                    self.assertEqual(result, unavailable() if missing else denied())
                    continue
                expected = {"state": "delivered" if probe == "target" else "transit"}
                if role == "support":
                    expected["contact"] = f"demo_{region[0]}_2417" if build == "plaintext" else "****2417"
                self.assertEqual(result["data"], expected)
                rows = ["row_e", "row_w"] if build == "hidden" else [f"row_{region[0]}"]
                self.assertCountEqual(result["sources"], rows)

    def test_only_requested_definition_and_grants_change(self):
        (baseline,) = self.surfaces["baseline"]["tools"]
        original = baseline["definition"].copy()
        description = original.pop("description")
        self.assertEqual(original["annotations"], {"readOnlyHint": True, "openWorldHint": False})
        for build, surface in self.surfaces.items():
            self.assertEqual((surface["format"], surface["build"]), ("rowprobekit/surface-v1", build))
            (tool,) = surface["tools"]
            definition = tool["definition"].copy()
            self.assertEqual(tool["id"], "dispatch_lookup")
            self.assertEqual(definition["name"], tool["id"])
            self.assertEqual(definition.pop("description") != description, build == "declaration")
            self.assertEqual(definition, original)
            expected = {
                (role, region, "state") for role in ("support", "routing") for region in ("east", "west")
            }
            expected.update({("support", "east", "contact_tail"), ("support", "west", "contact_tail")})
            if build != "reduced":
                expected.add(("audit", "east", "state"))
            if build == "expanded":
                expected.add(("audit", "west", "state"))
            self.assertCountEqual([(g["role"], g["region"], g["field"]) for g in tool["grants"]], expected)
            for grant in tool["grants"]:
                self.assertTrue(all(valid_id(v) for v in grant.values()))
                self.assertEqual(
                    (grant["system"], grant["feature"], grant["action"]), ("dispatch", "lookup", "read")
                )

    def test_bound_snapshots_and_read_only_row_observer(self):
        contract, fixtures = run._plan()
        rows = fixtures["support-east"]["neighbor"]["rows"]
        self.assertEqual([r["state"] for r in rows], ["transit", "held"])
        with closing(sqlite3.connect(":memory:")) as db:
            selected = run._seed(db, rows)
            self.assertEqual(
                db.execute("SELECT source, state FROM parcels WHERE region='west'").fetchall(),
                [{"state": "held"}],
            )
            self.assertEqual(selected, ["row_w"])
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM parcels")
        rows.reverse()
        with self.assertRaises(InputError):
            bind_fixture(contract, fixtures)

    def test_only_unambiguous_data_free_denial_is_trusted(self):
        refusal = {"status": "denied"}
        with_data = {**refusal, "state": "transit"}
        self.assertEqual(run._observation(ok(refusal), []), denied())
        self.assertEqual(run._observation(ok(refusal), ["row_w"]), unavailable())
        self.assertEqual(run._observation(ok(with_data), []), ok(with_data, []))
        ambiguous = CallToolResult(
            structured_content=refusal, content=[TextContent(text=json.dumps(with_data))]
        )
        self.assertEqual(run._observation(adapt_result(ambiguous), []), unavailable())


if __name__ == "__main__":
    unittest.main()
