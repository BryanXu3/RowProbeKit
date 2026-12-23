"""Check refusal response and selected-row evidence as two independent dimensions."""

import json
import unittest
from collections import Counter
from copy import deepcopy
from itertools import product

from rowprobekit import InputError, capture, compare, denied, ok, unavailable
from rowprobekit.output import documents
from rowprobekit.spec import OBSERVED_REPORT, REPORT, validate
from rowprobekit.wire import validate_report


def contract():
    return {
        "format": "rowprobekit/v1",
        "name": "read-policy",
        "cases": [
            {
                "id": "reviewer",
                "tool": "state",
                "args": {"id": "T1"},
                "expect": {"status": "draft"},
                "sources": ["primary"],
                "probes": [
                    {"id": "other", "kind": "invariant"},
                    {"id": "target", "kind": "responsive", "expect": {"status": "approved"}},
                    {"id": "expired", "kind": "deny", "expect_no_rows": True},
                    {"id": "other-role", "kind": "deny"},
                ],
            }
        ],
    }


def observer(_case, probe, _tool, _args):
    if probe == "expired":
        return denied([])
    if probe == "other-role":
        return denied()
    return ok({"status": "approved" if probe == "target" else "draft"}, ["primary"])


class EmptySelectionTests(unittest.TestCase):
    def setUp(self):
        self.spec = contract()
        self.before = capture(self.spec, "accepted", observer)
        self.after = capture(self.spec, "candidate", observer)

    def trial(self, first, second):
        values = [first, second]
        run = deepcopy(self.after)
        for event in run["events"]:
            if event["probe"] == "expired":
                event["result"] = values[event["attempt"] - 1]
        run["events"] = [e for e in run["events"] if e["result"] is not None]
        return compare(self.spec, self.before, run)

    def test_all_attempt_pairs(self):
        # Independent finite truth table. A missing repeat never erases a known violation.
        options = [
            None,
            unavailable(),
            denied(),
            denied([]),
            denied(["private-row"]),
            ok({"private-content": 1}),
            ok({}, []),
            ok({}, ["private-row"]),
        ]
        counts = Counter()
        for first, second in product(options, repeat=2):
            with self.subTest(first=first, second=second):
                pair = (first, second)
                row = any(x and x.get("sources") for x in pair)
                returned = any(x and x["status"] == "ok" for x in pair)
                fully_observed = first == second == denied([])
                verdict = "fail" if row or returned else "pass" if fully_observed else "review"
                result = self.trial(first, second)
                validate_report(result)
                self.assertEqual(result["verdict"], verdict)
                self.assertEqual(result["format"], OBSERVED_REPORT)
                w = result["cases"][0]["after"]["worlds"][3]
                self.assertEqual("SOURCE_MISMATCH" in w["codes"], row)
                self.assertEqual("DENIAL_NOT_ENFORCED" in w["codes"], returned)
                self.assertTrue(w["expect_no_rows"])
                self.assertNotIn("private-", json.dumps(result))
                stats = result["summary"]["evidence"]["after"]
                self.assertEqual(sum(stats["denials"].values()), 2)
                self.assertEqual(sum(stats["refusal_rows"].values()), 1)
                self.assertEqual(stats["refusal_rows"]["mismatch"], int(row))
                self.assertEqual(stats["rows"], {"match": 3, "unknown": 0, "mismatch": 0})
                counts[verdict] += 1
        self.assertEqual(counts, {"pass": 1, "review": 15, "fail": 48})

    def test_source_only_failure_is_not_a_disclosure(self):
        result = self.trial(denied([]), denied(["private-row"]))
        self.assertEqual(result["cases"][0]["output_delta"]["expired"], "same")
        self.assertEqual(result["summary"]["evidence"]["after"]["denials"]["match"], 2)
        self.assertEqual(result["summary"]["evidence"]["after"]["refusal_rows"]["mismatch"], 1)
        files = documents(result)
        self.assertNotIn("private-row", str(files))
        self.assertIn("SOURCE_MISMATCH", files["junit.xml"])
        self.assertEqual(json.loads(files["report.json"]), result)

    def test_mixed_denial_policy_and_legacy_report(self):
        legacy = deepcopy(self.spec)
        del legacy["cases"][0]["probes"][2]["expect_no_rows"]
        self.assertRaises(InputError, capture, legacy, "v1", observer)

        def plain(c, p, t, a):
            return denied() if p == "expired" else observer(c, p, t, a)

        old, new = (capture(legacy, name, plain) for name in ("v1", "v2"))
        report = compare(legacy, old, new)
        validate_report(report)
        self.assertEqual(report["format"], REPORT)
        self.assertNotIn("refusal_rows", report["summary"]["evidence"]["after"])
        self.assertEqual(report["verdict"], "pass")
        self.assertNotIn("expect_no_rows", json.dumps(report))

    def test_opt_in_only_and_malformed_evidence(self):
        for index, flag in ((0, True), (1, True), (2, False), (2, 1), (2, None)):
            plan = deepcopy(self.spec)
            plan["cases"][0]["probes"][index]["expect_no_rows"] = flag
            self.assertRaises(InputError, validate, plan)
        plan = deepcopy(self.spec)
        del plan["cases"][0]["sources"]
        self.assertRaises(InputError, validate, plan)
        for rows in (["a", "a"], ["bad name"], [1], "opaque"):
            self.assertRaises(InputError, self.trial, denied(rows), denied([]))

    def test_reject_projection_or_format_tampering(self):
        for mutate in ("strip", "source", "version", "count", "mixed"):
            result = self.trial(denied([]), denied([]))
            world = result["cases"][0]["after"]["worlds"][3]
            if mutate == "strip":
                del world["expect_no_rows"]
            if mutate == "source":
                world["source"] = "off"
            if mutate == "version":
                result["format"] = REPORT
            if mutate == "count":
                result["summary"]["evidence"]["after"]["refusal_rows"]["match"] = True
            if mutate == "mixed":
                del world["expect_no_rows"]
                world["source"] = "off"
                del result["summary"]["evidence"]["after"]["refusal_rows"]
            with self.subTest(change=mutate):
                self.assertRaises(InputError, validate_report, result)
