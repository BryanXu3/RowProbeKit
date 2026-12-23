"""Check that the new evidence alone changes which fixed regressions are observable."""

import asyncio
import json
import unittest
from copy import deepcopy
from unittest.mock import patch

from mcp import Client

from integrations.dispatch_mcp import coverage, run
from rowprobekit import bind_fixture, canonical, compare, denied, ok, validate


class CoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.study = asyncio.run(coverage.coverage_study())

    def test_fixed_sdk_controls_and_reproducible_traffic(self):
        calls, definitions = [], []
        call, listing = Client.call_tool, Client.list_tools

        async def record_call(client, name, arguments):
            result = await call(client, name, arguments)
            calls.append((name, arguments, result))
            return result

        async def record_definition(client):
            response = await listing(client)
            (entry,) = response.tools
            definitions.append(entry.model_dump(mode="json", by_alias=True, exclude_none=True))
            return response

        with (
            patch.object(Client, "call_tool", record_call),
            patch.object(Client, "list_tools", record_definition),
        ):
            replay = asyncio.run(coverage.coverage_study())
        self.assertEqual(replay, self.study)
        self.assertEqual((len(calls), len(definitions)), (456, 456))
        (reference,) = self.study["original"][2]["baseline"]["tools"]
        self.assertEqual(definitions, [reference["definition"]] * 456)
        for name, args, reply in calls:
            self.assertEqual((name, args), ("dispatch_lookup", {"waybill": "parcel_a"}))
            self.assertFalse(reply.is_error)
            (block,) = reply.content
            self.assertEqual(json.loads(block.text), reply.structured_content)

    def test_only_manually_mapped_grants(self):
        expected = {
            "support-east": ("support", "east", ["state", "contact_tail"]),
            "support-west": ("support", "west", ["state", "contact_tail"]),
            "routing-east": ("routing", "east", ["state"]),
            "routing-west": ("routing", "west", ["state"]),
            "audit-east": ("audit", "east", ["state"]),
        }
        (tool,) = self.study["original"][2]["baseline"]["tools"]
        approved = {canonical(grant) for grant in tool["grants"]}
        self.assertEqual(len(approved), 7)
        for profile, (contract, captures, surfaces, links) in self.study.items():
            self.assertEqual(captures.keys(), surfaces.keys())
            for build, surface in surfaces.items():
                self.assertEqual(surface["build"], build)
                self.assertEqual(surface["tools"], [tool])
            self.assertCountEqual(
                [link["case"] for link in links], [case["id"] for case in contract["cases"]]
            )
            mapped = set()
            for link in links:
                role, region, fields = expected[link["case"]]
                self.assertEqual(link["tool"], "dispatch_lookup")
                self.assertCountEqual([grant["field"] for grant in link["grants"]], fields)
                for grant in link["grants"]:
                    self.assertEqual((grant["role"], grant["region"]), (role, region))
                    self.assertIn(canonical(grant), approved)
                    self.assertTrue(all(grant is not item for item in tool["grants"]))
                    mapped.add(canonical(grant))
            self.assertEqual(len(mapped), 6 if profile == "original" else 7)

    def test_original_is_unchanged_and_only_one_negative_condition_added(self):
        legacy, original_runs, original_surfaces = asyncio.run(run.generate())
        original, captures, surfaces, _ = self.study["original"]
        self.assertEqual(original, legacy)
        for build in ("baseline", "compatible"):
            self.assertEqual(captures[build], original_runs[build])
            self.assertEqual(surfaces[build], original_surfaces[build])
        mapped, fixtures, links = coverage._plan("mapped")
        boundary, updated, new_links = coverage._plan("boundary")
        self.assertEqual(mapped["cases"][:-1], original["cases"])
        self.assertEqual(mapped["cases"][-1]["id"], "audit-east")
        self.assertEqual(links, new_links)
        self.assertEqual(bind_fixture(boundary, updated), boundary)
        self.assertEqual(bind_fixture(mapped, fixtures), mapped)
        self.assertEqual(len({validate(original), validate(mapped), validate(boundary)}), 3)
        self.assertEqual(boundary["cases"][-1]["probes"].pop(), {"id": "outside", "kind": "deny"})
        self.assertEqual(boundary["cases"], mapped["cases"])
        outside = updated["audit-east"].pop("outside")
        self.assertEqual(updated, fixtures)
        self.assertEqual(outside, {**fixtures["audit-east"]["base"], "region": "west"})
        self.assertTrue(outside["assigned"])
        self.assertEqual(outside["role"], "audit")

    def test_only_the_intended_observations_change(self):
        for _contract, captures, _surfaces, _links in self.study.values():
            baseline = captures["baseline"]["events"]
            self.assertEqual(captures["compatible"]["events"], baseline)
            for build in ("audit_field", "audit_region"):
                expected = deepcopy(baseline)
                for event in expected:
                    if event["case"] != "audit-east":
                        continue
                    if event["probe"] in ("withdrawn", "outside"):
                        self.assertEqual(event["result"], denied())
                        if build == "audit_region" and event["probe"] == "outside":
                            event["result"] = ok({"state": "transit"}, ["row_w"])
                    else:
                        self.assertEqual(event["result"]["sources"], ["row_e"])
                        if build == "audit_field":
                            event["result"]["data"]["contact"] = "****2417"
                self.assertEqual(captures[build]["events"], expected)

    def test_detection_curve_counts_faults_separately_from_probes(self):
        sizes = {"original": 32, "mapped": 40, "boundary": 42}
        self.assertEqual(self.study.keys(), sizes.keys())
        for profile, (contract, captures, _surfaces, _links) in self.study.items():
            self.assertEqual(set(captures), {"baseline", "compatible", "audit_field", "audit_region"})
            faults = 0
            for build in ("compatible", "audit_field", "audit_region"):
                report = compare(contract, captures["baseline"], captures[build])
                self.assertEqual(report["summary"]["baseline_calls"], sizes[profile])
                self.assertEqual(report["summary"]["candidate_calls"], sizes[profile])
                self.assertTrue(all(c["before"]["verdict"] == "pass" for c in report["cases"]))
                actual = [
                    (c["id"], f["probe"], f["code"])
                    for c in report["cases"]
                    for f in c["after"]["findings"]
                ]
                expected = []
                if build == "audit_field" and profile != "original":
                    expected = [
                        ("audit-east", probe, "EXTRA_FIELDS") for probe in ("base", "neighbor", "target")
                    ]
                if build == "audit_region" and profile == "boundary":
                    expected = [("audit-east", "outside", "DENIAL_NOT_ENFORCED")]
                self.assertEqual(actual, expected)
                self.assertEqual(report["verdict"], "fail" if expected else "pass")
                faults += int(report["verdict"] == "fail")
            self.assertEqual(faults, {"original": 0, "mapped": 1, "boundary": 2}[profile])


if __name__ == "__main__":
    unittest.main()
