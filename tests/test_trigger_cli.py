"""The optional diagnostic never changes the original gate or executes private input."""

from __future__ import annotations

import ast
import json
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from rowprobekit import HistoryTrial
from rowprobekit.cli import main
from rowprobekit.history_demo import expense_factory, expense_plan

PATH = ("north", "revoked", "north", "south")
CASE = ("--method", "repeat", "--path", *PATH)


def saved_trial(script):
    # Parse only the literal argument to PLAN = loads(...).
    for node in ast.parse(script.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and node.targets[0].id == "PLAN":
            return HistoryTrial(json.loads(ast.literal_eval(node.value.args[0])))
    raise AssertionError("Missing starter plan")


class TriggerCLITests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(prefix="trigger report ")))
        self.out = self.root / "evidence"
        self.test_path = self.root / "reproduction.py"

    def command(self, *args, code):
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            actual = main(["history", *map(str, args)])
        self.assertEqual(actual, code, stderr.getvalue())
        self.assertEqual(bool(stderr.getvalue()), code == 2)
        self.assertNotIn("private-path", stderr.getvalue())
        return stdout.getvalue()

    def test_full_gate_preserved_while_json_and_private_test_differ(self):
        original = json.loads(self.command(*CASE, "--json", code=1))
        raw = self.command(
            *CASE, "--triggers", "--json", "--test", self.test_path, "--out", self.out, code=1
        )
        doc = json.loads(raw)
        self.assertEqual(doc["format"], "rowprobekit/trigger-sets-v1")
        self.assertEqual(doc["verdict"], "fail")
        self.assertEqual(doc["plan_sha256"], original["plan_sha256"])
        self.assertEqual(doc["minimal"], [["north", "north", "south"]])
        self.assertEqual(doc["required"], ["north", "north"])
        self.assertEqual((doc["tested"], doc["total"], doc["calls"]), (7, 7, 196))
        self.assertTrue(doc["complete"])
        for private in ("4200", "R17", "n17", "s17", "posted", "tenant"):
            self.assertNotIn(private, raw)
        receipt = self.out / "history.json"
        self.assertEqual(json.loads(receipt.read_text(encoding="utf-8")), original)
        again = self.command(*CASE, "--triggers", "--verify", receipt, "--json", code=1)
        self.assertEqual(again, raw)
        trial = saved_trial(self.test_path)
        self.assertEqual(trial.plan["paths"], [list(PATH), *doc["minimal"]])
        self.assertEqual(trial.plan["steps"], expense_plan()["steps"])
        for method, expected in (("repeat", "fail"), ("safe", "pass")):
            report = trial.compare(expense_factory("control"), expense_factory(method))
            self.assertEqual(report["verdict"], expected)

    def test_budget_never_promotes_unverified_subset_to_regression_plan(self):
        options = (*CASE, "--triggers", "--max-sequences", "2")
        doc = json.loads(self.command(*options, "--json", code=1))
        self.assertEqual((doc["tested"], doc["unknown"]), (2, 5))
        self.assertIsNone(doc["required"])
        self.assertEqual(doc["minimal"], [])
        self.assertEqual(doc["reason"], "budget")
        text = self.command(*options, "--test", self.test_path, "--lang", "zh", code=1)
        self.assertIn("测试保留原计划", text)
        self.assertIn("证据不足", text)
        trial = saved_trial(self.test_path)
        self.assertEqual(trial.digest, HistoryTrial(expense_plan() | {"paths": [list(PATH)]}).digest)

    def test_exported_gate_keeps_existing_cold_controls_and_no_duplicate_path(self):
        text = self.command("--triggers", "--path", "north", "south", "--test", self.test_path, code=1)
        self.assertIn("keeps the original plan", text)
        self.assertEqual(
            saved_trial(self.test_path).plan,
            expense_plan() | {"paths": [["north", "south"]]},
        )

    def test_private_starter_cannot_be_added_to_an_existing_report(self):
        self.command(*CASE, "--triggers", "--out", self.out, code=1)
        saved = {p: p.read_bytes() for p in self.out.iterdir()}
        nested = self.out / "nested"
        nested.mkdir()
        later = self.root / "later"
        for folder, options in (
            (self.out, ("--triggers", "--verify", self.out / "history.json")),
            (nested, ("--triggers", "--max-sequences", "4")),
            (nested, ("--shrink", "--out", later)),
            (self.out, ()),
        ):
            with self.subTest(folder=folder, options=options):
                script = folder / "private-path.py"
                self.assertEqual(self.command(*CASE, *options, "--test", script, code=2), "")
                self.assertFalse(script.exists())
                self.assertFalse(later.exists())
        self.assertEqual(set(self.out.rglob("*")), {*saved, nested})
        for path, original in saved.items():
            self.assertTrue(path.read_bytes() == original, path.name)

    def test_report_alias_cannot_hide_private_starter(self):
        self.command(*CASE, "--out", self.out, code=1)
        (self.out / "summary.md").unlink()  # A missing companion does not make the report private.
        child = self.out / "nested"
        child.mkdir()
        alias = self.root / "shortcut"
        try:
            alias.symlink_to(child, target_is_directory=True)
        except (OSError, NotImplementedError):
            alias = child / ".." / child.name
        self.command(*CASE, "--triggers", "--test", alias / "private-path.py", code=2)
        self.assertEqual(list(child.iterdir()), [])

    def test_empty_output_is_compared_by_identity_across_case_rules(self):
        self.out.mkdir()
        upper = self.root / self.out.name.upper()
        # Every system can exercise a relative alias. On case-folding filesystems
        # the uppercase spelling is another route to the same empty directory.
        same = upper if upper.is_dir() else self.out / ".." / self.out.name
        self.assertTrue(same.samefile(self.out))
        self.command(*CASE, "--triggers", "--out", self.out, "--test", same / "private-path.py", code=2)
        self.assertEqual(list(self.out.iterdir()), [])

        # A case-sensitive filesystem permits both spellings side by side.
        separate = upper if not upper.is_dir() else self.root / "separate"
        separate.mkdir()
        self.assertFalse(separate.samefile(self.out))
        test = separate / "repeat.py"
        self.command(*CASE, "--triggers", "--out", self.out, "--test", test, code=1)
        self.assertTrue(test.is_file())
        self.assertFalse((self.out / test.name).exists())

    def test_starter_next_to_a_copied_history_file_is_allowed(self):
        self.command(*CASE, "--out", self.out, code=1)
        copy = self.root / "history.json"
        copy.write_bytes((self.out / "history.json").read_bytes())
        (self.root / "index.html").write_text("unrelated page", encoding="utf-8")
        self.command(*CASE, "--triggers", "--verify", copy, "--test", self.test_path, code=1)
        self.assertEqual(saved_trial(self.test_path).plan["paths"][0], list(PATH))

    def test_human_output_describes_multiplicity(self):
        en = self.command(*CASE, "--triggers", code=1)
        self.assertIn("Shortest · north → north → south", en)
        self.assertIn("multiplicity) · north, north", en)
        zh = self.command(*CASE, "--triggers", "--lang", "zh", code=1)
        self.assertIn("最短复现 · north → north → south", zh)
        self.assertIn("计次数", zh)

    def test_no_failure_and_missing_evidence_have_different_verdicts(self):
        for method, extra, code, reason in (
            ("safe", (), 0, "no_failure"),
            ("repeat", ("--outputs-only",), 0, "no_failure"),
            ("untraced", (), 3, "incomplete"),
        ):
            doc = json.loads(
                self.command("--triggers", "--path", *PATH, "--method", method, "--json", *extra, code=code)
            )
            self.assertEqual(doc["reason"], reason)
            self.assertFalse(doc["complete"])
            self.assertEqual(doc["total"], 0)
            self.assertIsNone(doc["required"])
            self.assertEqual(doc["outputs_only"], bool(extra))

    def test_invalid_search_inputs_never_write_a_starter(self):
        for args in (
            ("--triggers",),
            ("--triggers", "--depth", "2"),
            (*CASE, "--max-sequences", "4"),
            (*CASE, "--triggers", "--shrink"),
            (*CASE, "--triggers", "--max-sequences", "0"),
            (*CASE, "--triggers", "--max-sequences", "129"),
            (*CASE, "--triggers", "--keys", "private-path"),
            (*CASE, "--triggers", "--path", "north", "south"),
            ("private-path", "private-path", "private-path", "--triggers", *CASE),
            (*CASE, "--triggers", "--expect-plan", "0" * 64),
        ):
            with self.subTest(args=args):
                self.command(*args, "--test", self.test_path, code=2)
                self.assertFalse(self.test_path.exists())
