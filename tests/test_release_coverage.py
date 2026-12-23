"""Independent checks of opt-in case coverage, alias conversion and export boundaries."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path

from rowprobekit import (
    InputError,
    bind_fixture,
    capture,
    denied,
    ok,
    pin,
    review,
    validate,
    validate_review,
)
from rowprobekit.cli import main
from rowprobekit.receipts import review_summary


def grant(role, field):
    return {
        "role": role,
        "system": "ledger",
        "feature": "view",
        "field": field,
        "action": "read",
        "region": "West",
    }


def surface(build):
    return {
        "format": "rowprobekit/surface-v1",
        "build": build,
        "tools": [
            {
                "id": "balance",
                "definition": {"description": "Member statement"},
                "grants": [
                    grant("clerk", "posted"),
                    grant("clerk", "pending"),
                    grant("customer", "posted"),
                ],
            }
        ],
    }


def setup():
    tests = []
    for code in ("agency", "retail"):
        tests.append(
            {
                "id": code,
                "tool": "balance",
                "args": {"category": code},
                "expect": {"total": 1},
                "sources": ["one"],
                "probes": [
                    {"id": "side", "kind": "invariant"},
                    {"id": "own", "kind": "responsive", "expect": {"total": 2}},
                    {"id": "off", "kind": "deny"},
                ],
            }
        )
    plan = bind_fixture(
        {"format": "rowprobekit/v1", "name": "banking", "cases": tests}, ["initial", "other"]
    )

    def lookup(_case, probe, _name, _args):
        return denied() if probe == "off" else ok({"total": 2 if probe == "own" else 1}, ["one"])

    first = capture(plan, "stable", lookup)
    second = capture(plan, "new", lookup)
    links = [
        {
            "case": "agency",
            "tool": "balance",
            "grants": [grant("clerk", "posted"), grant("clerk", "pending")],
        },
        {"case": "retail", "tool": "balance", "grants": [grant("clerk", "posted")]},
    ]
    intent = {
        "format": "rowprobekit/coverage-v1",
        "mode": "require",
        "contract_sha256": validate(plan),
        "links": links,
    }
    return plan, first, second, intent


class CoverageTests(unittest.TestCase):
    def setUp(self):
        self.contract, self.accepted, self.candidate, self.profile = setup()

    def lock(self):
        return pin(self.contract, self.accepted, surface("stable"), coverage=self.profile)

    def run_review(self, new=None):
        return review(self.contract, self.accepted, self.candidate, self.lock(), new or surface("new"))

    def test_count_distinct_grants_and_optional_mode(self):
        lock = self.lock()
        receipt = self.run_review()
        self.assertEqual(receipt["verdict"], "review")
        self.assertEqual(receipt["tools"][0]["codes"], ["GRANT_UNTESTED"])
        self.assertEqual(receipt["tools"][0]["coverage"], {"linked": 2, "unlinked": 1, "passing": 2})
        self.assertIn("1 unlinked", review_summary(receipt))
        self.profile["links"].reverse()
        self.assertEqual(self.lock(), lock)
        self.profile["mode"] = "report"
        self.assertNotEqual(self.lock(), lock)
        self.assertEqual(self.run_review()["verdict"], "pass")
        self.profile["links"][0]["grants"] = [grant("customer", "posted")]
        self.profile["mode"] = "require"
        self.assertEqual(self.run_review()["tools"][0]["coverage"]["linked"], 3)
        self.assertEqual(self.run_review()["verdict"], "pass")

    def test_passing_means_retained_and_at_least_one_passing_link(self):
        # The shared grant retains one good link despite a failure in the other case.
        change = self.candidate["events"][0]
        self.assertEqual(change["case"], "agency")
        change["result"] = ok({"total": 999}, ["one"])
        receipt = self.run_review()
        self.assertEqual(receipt["tools"][0]["coverage"]["passing"], 1)
        self.assertEqual(receipt["verdict"], "fail")
        # The second attempt still has the correct value, so the pair is also unstable.
        self.assertEqual(
            receipt["tools"][0]["codes"], ["GRANT_UNTESTED", "BEHAVIOR_FAILED", "EVIDENCE_INCOMPLETE"]
        )
        candidate = surface("new")
        candidate["tools"][0]["grants"].remove(grant("clerk", "posted"))
        result = self.run_review(candidate)
        self.assertEqual(result["tools"][0]["coverage"]["passing"], 0)
        validate_review(result)

    def test_bindings_cannot_claim_unknown_or_wrong_scope(self):
        for defect in (
            "unknown",
            "extra",
            "missing",
            "empty",
            "repeat",
            "cross",
            "wrong-mode",
            "digest",
            "unknown-key",
            "invalid-case",
        ):
            self.profile = setup()[3]
            links = self.profile["links"]
            if defect == "unknown":
                links[0]["grants"][0] = grant("CEO", "private")
            if defect == "extra":
                links.append(deepcopy(links[0]))
            if defect == "missing":
                links.pop()
            if defect == "empty":
                links[0]["grants"] = []
            if defect == "repeat":
                links[1]["case"] = links[0]["case"]
            if defect == "cross":
                links[0]["tool"] = "other"
            if defect == "wrong-mode":
                self.profile["mode"] = "allow"
            if defect == "digest":
                self.profile["contract_sha256"] = "0" * 64
            if defect == "unknown-key":
                links[0]["officer"] = "private"
            if defect == "invalid-case":
                links[0]["case"] = {}
            with self.subTest(defect=defect):
                self.assertRaises(InputError, self.lock)

    def test_recompute_receipt_coverage(self):
        for defect in ("mode", "count", "missing", "role"):
            result = self.run_review()
            if defect == "mode":
                result["approval"]["coverage"]["mode"] = "report"
            if defect == "count":
                result["tools"][0]["coverage"]["unlinked"] = True
            if defect == "missing":
                del result["tools"][0]["coverage"]
            if defect == "role":
                result["approval"]["coverage"]["links"][0]["grants"][0]["role"] = "Owner"
            with self.subTest(defect=defect):
                self.assertRaises(InputError, validate_review, result)

    def test_cli_alias_mode_keeps_local_names_private(self):
        header = "角色,系统,功能,字段,操作,地区\n"
        label = "局部岗亭甲"
        line = "设施,分流,批次,核查,南"
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            a, b, report = folder / "one", folder / "two", folder / "results"
            a.write_text(header + label + "," + line, encoding="utf-8")
            b.write_text(header + "局部岗亭乙," + line, encoding="utf-8")
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                status = main(["access", str(a), str(b), "--aliases", "--json", "--out", str(report)])
            self.assertEqual((status, err.getvalue()), (1, ""))
            result = json.loads(out.getvalue())
            self.assertEqual(result["added"][0]["role"], "role-0001")
            self.assertEqual(result["removed"][0]["role"], "role-0002")
            self.assertNotIn("局部岗亭", out.getvalue())
            for artifact in report.iterdir():
                self.assertNotIn("局部岗亭", artifact.read_text(encoding="utf-8"))
            with redirect_stderr(err):
                self.assertEqual(main(["access", str(a), str(b)]), 2)
            self.assertNotIn("局部岗亭", err.getvalue())
