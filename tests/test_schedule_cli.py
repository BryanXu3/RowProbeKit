"""Regression paths, per-pass budgets and private output for the schedule command."""

import json
import os
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
from itertools import islice, product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from rowprobekit import HistoryTrial, InputError, canonical, extend_schedule, load, schedule_history
from rowprobekit.cli import main
from rowprobekit.history_demo import expense_plan
from rowprobekit.history_spec import MAX_CALLS, MAX_PATHS, MAX_PLAN_BYTES, PLAN


def _plan(names="ab"):
    return {
        "format": PLAN,
        "name": "orders",
        "steps": [
            {
                "id": key,
                "request": {"privateField": ["privateRequest", key]},
                "expect": {"privateReply": ["privateValue"]},
                "sources": ["privateSource"],
            }
            for key in names
        ],
        "paths": [list("aa")],
    }


def _padded(plan, remaining):
    request = plan["steps"][0]["request"]
    request["pad"] = "雪"
    request["pad"] += "x" * (MAX_PLAN_BYTES - len(canonical(plan)) - remaining)
    return plan


class ExtendScheduleTests(TestCase):
    def test_preserves_order_and_long_reproducers_and_adds_only_new_prefixes(self):
        plan = _plan("abc")
        plan["paths"] = [list("bcaabcab"), list("aa"), list("aab"), list("cb")]
        original = deepcopy(plan)
        base = HistoryTrial(plan)
        result = extend_schedule(plan, budget=40)
        trial = HistoryTrial(result)
        self.assertEqual(plan, original)
        self.assertEqual(result, extend_schedule(plan, budget=40))
        self.assertEqual(trial.paths[: len(base.paths)], base.paths)
        self.assertGreater(trial.calls_per_pass, base.calls_per_pass)
        self.assertLessEqual(trial.calls_per_pass, 40)
        self.assertEqual(result["steps"], original["steps"])
        prefixes = {p[:end] for p in base.paths for end in range(2, len(p) + 1)}
        for added in trial.paths[len(base.paths) :]:
            self.assertNotIn(added, prefixes)
            self.assertIn(len(added), (2, 3, 4))
        result["steps"][0]["request"]["privateField"].clear()
        result["paths"][0].clear()
        self.assertEqual(plan, original)

    def test_tight_budget_keeps_existing_pair_and_fits_a_new_pair_or_longer_repeat(self):
        extended = extend_schedule(_plan(), budget=6)
        self.assertEqual(extended["paths"][0], list("aa"))
        self.assertEqual(len(extended["paths"]), 2)
        self.assertNotEqual(extended["paths"][1], list("aa"))
        self.assertEqual(HistoryTrial(extended).calls_per_pass, 6)
        single = _plan("a")
        self.assertEqual(extend_schedule(single, budget=6)["paths"], [list("aa"), list("aaa")])
        single["paths"] = [list("aaaa")]
        self.assertEqual(extend_schedule(single, budget=20), single)

    def test_budget_includes_all_original_calls_and_accepts_only_integers(self):
        plan = _plan()
        for budget in (4, 5):
            result = extend_schedule(plan, budget=budget)
            self.assertEqual(result, plan)
            result["paths"].clear()
            self.assertEqual(plan, _plan())
        for budget in (-1, 3, 4.0, "4", MAX_CALLS + 1):
            with self.subTest(budget=budget), self.assertRaises(InputError):
                extend_schedule(plan, budget=budget)
        with self.assertRaises(InputError):
            extend_schedule(_plan("a") | {"paths": []}, budget=True)
        with self.assertRaises(InputError):
            extend_schedule(plan | {"depth": 1}, budget=4)

    def test_depth_plan_expands_in_order_only_when_a_new_path_fits(self):
        plan = _plan()
        del plan["paths"]
        plan["depth"] = 2
        base = HistoryTrial(plan)
        self.assertEqual(extend_schedule(plan, budget=12), plan)
        result = extend_schedule(plan, budget=13)
        self.assertNotIn("depth", result)
        trial = HistoryTrial(result)
        self.assertEqual(trial.paths[:-1], base.paths)
        self.assertEqual(len(trial.paths[-1]), 3)
        self.assertEqual(trial.calls_per_pass, 13)
        for depth in (1, 2):
            tight = _padded(deepcopy(plan) | {"depth": depth}, 1)
            self.assertEqual(extend_schedule(tight, budget=20), tight)

    def test_utf8_byte_limit_includes_separator_for_appended_paths(self):
        need = len(canonical(list("ab"))) + 1
        for room in (0, need - 1, need):
            with self.subTest(room=room):
                plan = _padded(_plan(), room)
                result = extend_schedule(plan, budget=6)
                if room < need:
                    self.assertEqual(result, plan)
                else:
                    self.assertEqual(len(canonical(result)), MAX_PLAN_BYTES)
                    self.assertEqual(HistoryTrial(result).calls_per_pass, 6)
        with self.assertRaises(InputError):
            extend_schedule(_padded(_plan(), -1), budget=6)

    def test_full_path_table_counts_cold_controls_and_preserves_last_free_slot(self):
        names = "abcdefghijklm"
        plan = _plan(names)
        plan["paths"] = [list(p) for p in islice(product(names, repeat=3), MAX_PATHS - len(names))]
        self.assertEqual(extend_schedule(plan, budget=MAX_CALLS), plan)
        plan["paths"].pop()
        result = HistoryTrial(extend_schedule(plan, budget=MAX_CALLS))
        self.assertEqual(len(result.paths), MAX_PATHS)
        self.assertEqual(result.paths[:-1], HistoryTrial(plan).paths)
        self.assertLessEqual(result.calls_per_pass, MAX_CALLS)


class ScheduleCLITests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(prefix="private plan ")))
        self.src = self.root / "private-input.json"
        self.dest = self.root / "private-output.json"
        self.plan = _plan() | {"paths": [list("aa"), list("baabab")]}
        self.src.write_bytes(canonical(self.plan))

    def invoke(self, *flags, status=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = main(["schedule", str(self.src), *map(str, flags)])
            except SystemExit as exc:
                code = exc.code
        self.assertEqual(code, status, err.getvalue())
        self.assertEqual(bool(err.getvalue()), status == 2)
        if status == 2:
            self.assertEqual(out.getvalue(), "")
        for token in (
            "privateField",
            "privateRequest",
            "privateReply",
            "privateValue",
            "privateSource",
            str(self.root),
        ):
            self.assertNotIn(token, out.getvalue() + err.getvalue())
        return out.getvalue()

    def test_preview_and_private_save_agree_on_all_calls_for_both_builds(self):
        with patch.object(HistoryTrial, "capture", side_effect=AssertionError("must not execute")):
            preview = json.loads(self.invoke("--budget", 12, "--json"))
            self.assertEqual(list(self.root.iterdir()), [self.src])
            saved = json.loads(self.invoke("--budget", 12, "--json", "--out", self.dest))
        self.assertFalse(preview["saved"])
        self.assertEqual(saved, preview | {"saved": True})
        result = load(self.dest)
        self.assertEqual(result, extend_schedule(self.plan, budget=12))
        self.assertEqual(result["paths"][:2], self.plan["paths"])
        self.assertEqual(saved["added"], result["paths"][2:])
        self.assertEqual(saved["removed"], [])
        self.assertEqual(saved["single_steps"], 2)
        self.assertEqual(saved["before_per_pass"], 10)
        self.assertEqual(saved["calls_per_pass"], 12)
        self.assertEqual(saved["total_two_versions_two_passes"], 48)
        self.assertEqual(saved["paths"], 5)
        self.assertEqual(saved["budget"], 12)
        self.assertEqual(load(self.src), self.plan)
        if os.name == "posix":
            self.assertEqual(self.dest.stat().st_mode & 0o777, 0o600)

    def test_replace_is_explicit_and_can_drop_all_warm_paths(self):
        self.invoke("--budget", 2, "--out", self.dest, status=2)
        self.assertFalse(self.dest.exists())
        saved = json.loads(self.invoke("--replace", "--budget", 2, "--out", self.dest, "--json"))
        self.assertEqual(load(self.dest), schedule_history(self.plan, budget=2))
        self.assertEqual(saved["removed"], self.plan["paths"])
        self.assertEqual(saved["added"], [])
        self.assertEqual(saved["calls_per_pass"], 2)
        self.assertEqual(saved["total_two_versions_two_passes"], 8)
        self.assertEqual(load(self.src), self.plan)
        rebuilt = json.loads(self.invoke("--replace", "--budget", 7, "--json"))
        paths = schedule_history(self.plan, budget=7)["paths"]
        self.assertTrue(paths)
        self.assertEqual(rebuilt["added"], [p for p in paths if p not in self.plan["paths"]])
        self.assertEqual(rebuilt["removed"], [p for p in self.plan["paths"] if p not in paths])

    def test_bilingual_previews_and_export_unchanged_builtin_from_run_py(self):
        self.assertIn("Preview only", self.invoke("--budget", 12))
        self.assertIn("每版每轮 12", self.invoke("--budget", 12, "--lang", "zh"))
        script = Path(__file__).resolve().parents[1] / "run.py"
        plan = expense_plan()
        budget = HistoryTrial(plan).calls_per_pass
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                script,
                "schedule",
                "--budget",
                str(budget),
                "--out",
                self.dest,
                "--json",
            ],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        summary = json.loads(result.stdout)
        self.assertTrue(summary["saved"])
        self.assertEqual(summary["added"], [])
        self.assertEqual(summary["removed"], [])
        self.assertEqual(load(self.dest), plan)

    def test_refuses_overwrites_symlinks_and_inappropriate_output_paths(self):
        self.dest.write_bytes(b"keep")
        for target in (
            self.src,
            self.dest,
            self.root / "bad.txt",
            self.root / "no-suffix",
            self.root / "absent" / "p.json",
        ):
            with self.subTest(target=target):
                self.invoke("--budget", 12, "--out", target, status=2)
        self.assertEqual(self.dest.read_bytes(), b"keep")
        self.assertEqual(self.src.read_bytes(), canonical(self.plan))
        self.assertEqual(set(self.root.iterdir()), {self.src, self.dest})
        if os.name == "posix":
            target = self.root / "missing.json"
            link = self.root / "dangling.json"
            link.symlink_to(target)
            self.invoke("--budget", 12, "--out", link, status=2)
            self.assertTrue(link.is_symlink())
            self.assertFalse(target.exists())

    def test_invalid_or_missing_inputs_do_not_echo_values_or_leave_files(self):
        for flags in (
            (),
            ("--budget", 9),
            ("--budget", MAX_CALLS + 1),
            ("--budget", 1, "--replace"),
            ("--budget", "privateValue"),
            ("--budget", 12, "--lang", "privateValue"),
        ):
            with self.subTest(flags=flags):
                self.invoke(*flags, "--out", self.dest, status=2)
                self.assertFalse(self.dest.exists())
        for content in (
            b'{"privateField":"privateValue"',
            canonical(self.plan | {"paths": [["a", "privateValue"]]}),
        ):
            self.src.write_bytes(content)
            self.invoke("--budget", 12, "--out", self.dest, "--json", status=2)
            self.assertFalse(self.dest.exists())
        self.src.unlink()
        self.invoke("--budget", 12, "--out", self.dest, status=2)
        self.assertFalse(self.dest.exists())

    def test_failed_public_summary_rolls_back_the_private_plan(self):
        with patch("sys.stdout") as output, redirect_stderr(StringIO()):
            output.write.side_effect = BrokenPipeError
            code = main(["schedule", str(self.src), "--budget", "12", "--out", str(self.dest)])
        self.assertEqual(code, 2)
        self.assertFalse(self.dest.exists())
        self.assertEqual(load(self.src), self.plan)
