"""No private requests in the inventory. No implicit execution or overwrites."""

import json
import os
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from rowprobekit import HistoryTrial, history_coverage, load
from rowprobekit.cli import main
from rowprobekit.history_demo import expense_factory, expense_plan


class CoverageCLITests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.original = self.root / "original.json"
        self.dest = self.root / "new-plan.json"
        plan = expense_plan()
        for step in plan["steps"]:
            step["request"]["privateField"] = "syntheticPrivateValue"
        plan["paths"] = [["north", "north", "south"]]
        self.trial = HistoryTrial(plan)
        self.original.write_text(json.dumps(plan), encoding="utf-8")

    def invoke(self, *args, status=0):
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            result = main(["coverage", *map(str, args)])
        public, error = stdout.getvalue(), stderr.getvalue()
        self.assertEqual(result, status, error)
        self.assertEqual(bool(error), status == 2)
        for token in ("privateField", "syntheticPrivateValue", "4200", "n17", str(self.root)):
            self.assertNotIn(token, public + error)
        return public

    def test_preview_explicit_write_and_minimum_budget(self):
        base = (self.original, "--extend", "repeat", "--vary", "tenant")
        low = json.loads(self.invoke(*base, "--budget", 2, "--json"))
        self.assertEqual(low["extension"]["added"], 0)
        self.invoke(*base, "--budget", 2, "--out", self.dest, status=2)
        self.assertFalse(self.dest.exists())
        command = (*base, "--budget", 3)
        first = json.loads(self.invoke(*command, "--json"))
        self.assertFalse(first["extension"]["saved"])
        self.assertFalse(self.dest.exists())
        self.assertEqual(first["extension"]["first"], ["south", "south", "north"])
        saved = json.loads(self.invoke(*command, "--json", "--out", self.dest))
        self.assertEqual(saved["extension"], {**first["extension"], "saved": True})
        extended = HistoryTrial(load(self.dest))
        self.assertEqual(extended.digest, first["extension"]["new_plan_sha256"])
        self.assertEqual(extended.paths[:-1], self.trial.paths)
        self.assertEqual(extended.plan["steps"], self.trial.plan["steps"])
        if os.name == "posix":
            self.assertEqual(self.dest.stat().st_mode & 0o777, 0o600)

    def test_invalid_inputs_do_not_change_existing_plan(self):
        original = self.original.read_bytes()
        for args in (
            ("--extend", "reuse"),
            ("--budget", 2),
            ("--out", self.dest),
            ("--vary", "missing"),
            ("--extend", "repeat", "--budget", 6145),
            ("--extend", "switch", "--budget", 4, "--out", self.original),
        ):
            with self.subTest(args=args):
                self.invoke(self.original, *args, status=2)
                self.assertFalse(self.dest.exists())
                self.assertEqual(self.original.read_bytes(), original)

    def test_receipt_is_observational_only_and_retains_its_own_failure(self):
        doc = self.trial.compare(expense_factory("control"), expense_factory("shared"))
        self.assertEqual(doc["verdict"], "fail")
        report = self.root / "history.json"
        report.write_text(json.dumps(doc), encoding="utf-8")
        self.assertEqual(json.loads(self.invoke(report, "--json")), history_coverage(doc))
        self.assertIn("已观测", self.invoke(report, "--lang", "zh"))
        self.invoke(report, "--extend", "switch", "--budget", 12, "--out", self.dest, status=2)
        self.invoke(report, "--vary", "tenant", status=2)
        self.assertFalse(self.dest.exists())
        self.assertEqual(load(report), doc)

    def test_no_inputs_scans_only_the_embedded_plan(self):
        self.assertEqual(json.loads(self.invoke("--json")), history_coverage(expense_plan()))
        self.assertIn("AAB", self.invoke("--lang", "zh"))
