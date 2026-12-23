"""Exercise sequence receipts and editable starters from outside the project."""

import json
import os
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from xml.etree import ElementTree

import rowprobekit
from rowprobekit import HistoryTrial, InputError, format_brief, load, save_history, unavailable
from rowprobekit.cli import main
from rowprobekit.history_demo import expense_factory, expense_plan
from rowprobekit.history_output import history_documents


class HistoryCLITests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(prefix="history test ")))
        self.page = self.root / "receipt"
        self.script = self.root / "test_history.py"

    def call(self, *args, status=0):
        result, errors = StringIO(), StringIO()
        with redirect_stdout(result), redirect_stderr(errors):
            rc = main(list(map(str, args)))
        self.assertEqual(rc, status, errors.getvalue())
        self.assertEqual(bool(errors.getvalue()), status == 2)
        self.assertNotIn("private-sentinel", errors.getvalue())
        return result.getvalue(), errors.getvalue()

    def run_script(self, *args, status):
        result = subprocess.run(
            [sys.executable, "-B", str(self.script), *args],
            cwd=self.root,
            capture_output=True,
            text=True,
            env={**os.environ, "PYTHONPATH": str(Path(rowprobekit.__file__).resolve().parents[1])},
            check=False,
            timeout=25,
        )
        self.assertEqual(result.returncode, status, result.stderr)
        return result.stdout

    def test_shared_expense_is_wrong_only_after_another_call(self):
        reply, _ = self.call("history", "--path", "north", "south", "--outputs-only", "--json")
        self.assertTrue(json.loads(reply)["outputs_only"])
        body, _ = self.call(
            "history", "--path", "north", "south", "--lang", "zh", "--out", self.page, status=1
        )
        self.assertIn("来源不符", body)
        self.assertIn("末步单独执行时通过", body)
        doc = load(self.page / "history.json")
        self.assertEqual(doc["summary"]["scheduled"], 14)
        self.assertEqual(doc["summary"]["after"]["cold"]["pass"], 5)
        self.assertEqual(doc["paths"][-1]["after"][1][1], {"reply": "match", "origin": "different"})
        self.assertEqual(
            self.call("explain", self.page / "history.json", "--lang", "zh", status=1)[0], body
        )
        self.call("history", "--method", "repeat", "--depth", 2)
        txt, _ = self.call("history", "--method", "repeat", "--depth", 3, status=1)
        self.assertIn("north → north → south", txt)
        self.call("history", "--depth", 8, status=2)

    def test_init_writes_one_editable_test_and_can_recheck_the_fix(self):
        starter = self.root / "my example"
        self.call("init", "--history", "--out", starter)
        self.script = starter / "test_rowprobe_history.py"
        if os.name == "posix":
            self.assertEqual(self.script.stat().st_mode & 0o077, 0)
        self.assertIn("FAIL", self.run_script("--check-only", status=1))
        self.assertEqual(list(self.root.iterdir()), [starter])
        body = self.script.read_text(encoding="utf-8")
        self.script.write_text(body.replace('METHOD = "shared"', 'METHOD = "safe"'), encoding="utf-8")
        self.assertIn("PASS", self.run_script("--out", self.page, status=0))
        self.call("history", "--method", "safe", "--verify", self.page / "history.json")
        self.call("init", "--history", "--out", starter, status=2)

    def test_selected_order_starter_and_junit_match_the_receipt(self):
        for method, status, errors, failures in (
            ("late", 1, 0, 1),
            ("untraced", 3, 1, 0),
            ("safe", 0, 0, 0),
        ):
            with self.subTest(method=method):
                folder = self.page / method
                self.script = self.root / (method + ".py")
                raw, _ = self.call(
                    "history",
                    "--method",
                    method,
                    "--path",
                    "north",
                    "revoked",
                    "--path",
                    "north",
                    "north",
                    "--out",
                    folder,
                    "--test",
                    self.script,
                    "--json",
                    status=status,
                )
                report = json.loads(raw)
                self.assertEqual(load(folder / "history.json"), report)
                self.assertEqual(self.run_script("--check-only", status=status), format_brief(report))
                suite = ElementTree.parse(folder / "junit.xml").getroot()
                self.assertEqual(int(suite.get("errors")), errors)
                self.assertEqual(int(suite.get("failures")), failures)
                self.assertEqual(int(suite.get("tests")), 7)
                self.assertEqual(len(suite.findall("testcase")), 7)

    def test_private_replay_verification_and_report_redaction(self):
        plan = expense_plan()
        plan["steps"][0]["request"]["memo"] = "private-sentinel"
        plan["steps"][0]["sources"] = ["privateSource"]
        plan["paths"] = [["north", "south"]]
        trial = HistoryTrial(plan)
        before = trial.capture("control", expense_factory("control"))
        after = trial.capture("change", expense_factory("shared"))
        files = [self.root / name for name in ("spec.json", "old.json", "new.json")]
        for path, obj in zip(files, (plan, before, after), strict=True):
            path.write_text(json.dumps(obj), encoding="utf-8")
        args = ["history", *files, "--expect-plan", trial.digest]
        self.call(*args, "--out", self.page, status=1)
        report = self.page / "history.json"
        self.assertEqual(load(report), trial.assess(before, after))
        self.assertEqual(
            {f.name for f in self.page.iterdir()}, {"history.json", "summary.md", "junit.xml", "index.html"}
        )
        for output in self.page.iterdir():
            text = output.read_text(encoding="utf-8")
            for token in ("private-sentinel", "privateSource", "4200", "posted", '"n17"'):
                self.assertNotIn(token, text)
        self.call(*args, "--verify", report, status=1)
        self.call(*args, "--verify", report, "--outputs-only", status=2)
        self.call("history", *files, "--expect-plan", "f" * 64, status=2)
        self.call(*args, "--method", "late", status=2)
        self.call(*args, "--test", self.script, status=2)
        self.call(*args, "--out", self.page, status=2)
        self.call("explain", files[1], status=2)
        files[-1].write_text('{"private-sentinel":true}', encoding="utf-8")
        out, error = self.call(*args, status=2)
        self.assertNotIn("private-sentinel", out + error)

    def test_mixed_verdict_keeps_reference_gap_after_deduplicating_prefixes(self):
        plan = expense_plan()
        plan["steps"] = plan["steps"][:1]
        plan["paths"] = [["north", "north"]]
        trial = HistoryTrial(plan)
        old = trial.capture("old", lambda: lambda _: unavailable())
        new = trial.capture("new", expense_factory())
        new["runs"][0]["results"] = [{"status": "denied"}]
        result = trial.assess(old, new)
        self.assertEqual([p["gate"] for p in result["paths"]], ["fail", "review"])
        self.assertIn("基准证据不全", format_brief(result, language="zh"))
        self.assertIn("Missing reference evidence", history_documents(result)["summary.md"])

    def test_rejects_conflicting_outputs_and_impossible_receipts(self):
        self.page.mkdir()
        self.call("history", "--test", self.page / "leak.py", "--out", self.page, status=2)
        self.assertEqual(list(self.page.iterdir()), [])
        saved = self.page / "note.txt"
        saved.write_text("keep", encoding="utf-8")
        self.call("history", "--test", self.script, "--out", self.page, status=2)
        self.assertFalse(self.script.exists())
        self.assertEqual(saved.read_text(encoding="utf-8"), "keep")
        report = HistoryTrial(expense_plan()).compare(expense_factory(), expense_factory("untraced"))
        report["verdict"] = "pass"
        with self.assertRaises(InputError):
            save_history(report, self.root / "invalid")
        self.assertFalse((self.root / "invalid").exists())
