"""Exact regression paths take priority over optional schedule extensions."""

import json
import subprocess
import sys
from copy import deepcopy
from itertools import islice, product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from rowprobekit import HistoryTrial, InputError, canonical, extend_schedule, load
from rowprobekit.history_spec import MAX_CALLS, MAX_PATHS, MAX_PLAN_BYTES, PLAN


def _plan(names="abcde", paths=("abc", "de")):
    return {
        "format": PLAN,
        "name": "privateSuite",
        "steps": [
            {
                "id": alias,
                "request": {"privateField": ["privateRequest", alias]},
                "expect": {"privateReply": "privateValue"},
                "sources": ["privateSource"],
            }
            for alias in names
        ],
        "paths": [list(p) for p in paths],
    }


def _padded(room):
    plan = _plan()
    request = plan["steps"][0]["request"]
    request["pad"] = "雪"
    request["pad"] += "x" * (MAX_PLAN_BYTES - len(canonical(plan)) - room)
    return plan


def _full_table():
    names = "abcdefghijklm"
    return _plan(names, islice(product(names, repeat=3), MAX_PATHS - len(names)))


class RequiredPathTests(TestCase):
    def test_preserves_exact_paths_and_order_then_uses_the_normal_planner(self):
        plan = _plan()
        required = [list(p) for p in ("ab", "abc", "aba", "ab", "abaabbcc")]
        original = deepcopy((plan, required))
        seeded = _plan(paths=("abc", "de", "ab", "aba", "abaabbcc"))
        result = extend_schedule(plan, budget=23, required_paths=required)
        self.assertEqual(result, seeded)
        self.assertEqual(HistoryTrial(result).calls_per_pass, 23)
        self.assertEqual(extend_schedule(result, budget=23, required_paths=required), seeded)
        self.assertEqual(extend_schedule(result, budget=23), seeded)
        extended = extend_schedule(plan, budget=35, required_paths=required)
        self.assertEqual(extended, extend_schedule(seeded, budget=35))
        self.assertGreater(HistoryTrial(extended).calls_per_pass, 23)
        result["steps"][0]["request"]["privateField"].clear()
        result["paths"][0].clear()
        result["paths"][2].clear()
        self.assertEqual((plan, required), original)

    def test_depth_expands_only_for_new_paths_and_counts_every_original_call(self):
        plan = _plan("ab", ())
        del plan["paths"]
        plan["depth"] = 2
        self.assertEqual(extend_schedule(plan, budget=10, required_paths=[list("ab")]), plan)
        required = [list("bba"), list("ba")]
        with self.assertRaisesRegex(InputError, "Budget"):
            extend_schedule(plan, budget=12, required_paths=required)
        expanded = extend_schedule(plan, budget=13, required_paths=required)
        self.assertEqual(HistoryTrial(expanded).paths, (*HistoryTrial(plan).paths, tuple("bba")))
        self.assertNotIn("depth", expanded)

    def test_strict_lists_known_aliases_lengths_and_budget(self):
        plan = _plan()
        for invalid in (
            False,
            0,
            "ab",
            {},
            (),
            (["a", "b"],),
            ["ab"],
            [("a", "b")],
            [[]],
            [["a"]],
            [["a"] * 9],
            [["a", "unknown"]],
            [["a", "bad id"]],
            [["a", 1]],
            [["a", []]],
            [["a", {}]],
            [["a", None]],
        ):
            with self.subTest(invalid=invalid), self.assertRaises(InputError):
                extend_schedule(plan, budget=30, required_paths=invalid)
        for budget in (True, 12.0, "12", 11, MAX_CALLS + 1):
            with self.subTest(budget=budget), self.assertRaises(InputError):
                extend_schedule(plan, budget=budget, required_paths=[list("ab")])
        for empty in (None, []):
            self.assertEqual(
                extend_schedule(plan, budget=22, required_paths=empty), extend_schedule(plan, budget=22)
            )

    def test_utf8_size_and_path_limits_include_singles_and_separators(self):
        required = [list("ab")] * 2
        need = len(canonical(required[0])) + 1
        with self.assertRaisesRegex(InputError, "256 KiB"):
            extend_schedule(_padded(need - 1), budget=12, required_paths=required)
        exact = extend_schedule(_padded(need), budget=22, required_paths=required)
        self.assertEqual(len(canonical(exact)), MAX_PLAN_BYTES)
        self.assertEqual(exact["paths"][-1], list("ab"))
        full = _full_table()
        existing = full["paths"][:1]
        self.assertEqual(extend_schedule(full, budget=MAX_CALLS, required_paths=existing), full)
        with self.assertRaisesRegex(InputError, "2048"):
            extend_schedule(full, budget=MAX_CALLS, required_paths=required)
        full["paths"].pop()
        last = HistoryTrial(extend_schedule(full, budget=MAX_CALLS, required_paths=required))
        self.assertEqual(len(last.paths), MAX_PATHS)
        self.assertEqual(last.paths[-1], tuple("ab"))


class RequiredPathCLITests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(prefix="private plans ")))
        self.src = self.root / "input.json"
        self.dest = self.root / "output.json"
        self.src.write_bytes(canonical(_plan()))

    def invoke(self, *flags, status=0):
        script = Path(__file__).resolve().parents[1] / "run.py"
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-S", script, "schedule", self.src, *map(str, flags)],
            cwd=self.root,
            text=True,
            capture_output=True,
            check=False,
            timeout=20,
        )
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertEqual(bool(result.stderr), status == 2)
        self.assertNotIn("private", result.stdout + result.stderr)
        if status == 2:
            self.assertEqual(result.stdout, "")
            self.assertEqual(list(self.root.iterdir()), [self.src])
            return result.stderr
        return result.stdout

    def test_repeatable_aliases_summary_and_saved_plan(self):
        flags = (
            "--budget",
            22,
            "--require-path",
            *"aba",
            "--require-path",
            *"acde",
            "--require-path",
            *"abc",
            "--require-path",
            *"aba",
        )
        self.assertIn("Kept 3 required paths.", self.invoke(*flags, "--lang", "en"))
        self.assertIn("已按要求保留 3 条完整路径", self.invoke(*flags, "--lang", "zh"))
        preview = json.loads(self.invoke(*flags, "--json"))
        self.assertEqual(list(self.root.iterdir()), [self.src])
        saved = json.loads(self.invoke(*flags, "--json", "--out", self.dest))
        self.assertEqual(saved, preview | {"saved": True})
        self.assertEqual(saved["required"], [list("aba"), list("acde"), list("abc")])
        self.assertEqual(saved["added"][:2], saved["required"][:2])
        self.assertEqual(saved["removed"], [])
        plan = load(self.dest)
        self.assertEqual(plan, extend_schedule(_plan(), budget=22, required_paths=saved["required"]))
        self.assertEqual(plan["paths"], _plan()["paths"] + saved["added"])
        self.assertEqual(saved["calls_per_pass"], HistoryTrial(plan).calls_per_pass)
        self.assertEqual(saved["total_two_versions_two_passes"], 4 * saved["calls_per_pass"])
        self.assertEqual(load(self.src), _plan())

    def test_replace_removes_old_paths_before_reserving_and_extending(self):
        for budget in (7, 16):
            with self.subTest(budget=budget):
                summary = json.loads(
                    self.invoke(
                        "--replace",
                        "--budget",
                        budget,
                        "--require-path",
                        *"ab",
                        "--out",
                        self.dest,
                        "--json",
                    )
                )
                expected = extend_schedule(_plan(paths=("ab",)), budget=budget)
                self.assertEqual(load(self.dest), expected)
                self.assertEqual(summary["before_per_pass"], 10)
                self.assertEqual(summary["required"], [list("ab")])
                self.assertEqual(
                    summary["removed"], [p for p in _plan()["paths"] if p not in expected["paths"]]
                )
                self.dest.unlink()

    def test_rejected_requests_never_save_a_partial_plan_or_echo_private_data(self):
        for flags in (
            ("--require-path",),
            ("--require-path", "a"),
            ("--require-path", *"aaaaaaaaa"),
            ("--require-path", "a", "privateRequest"),
            ("--require-path", *"ab", "--require-path", *"dc"),
        ):
            with self.subTest(flags=flags):
                self.invoke("--budget", 12, *flags, "--json", "--out", self.dest, status=2)
                self.assertEqual(load(self.src), _plan())
        flags = ("--require-path", *"ab", "--out", self.dest)
        self.assertIn("Budget", self.invoke("--replace", "--budget", 6, *flags, status=2))
        for plan, reason in ((_padded(0), "256 KiB"), (_full_table(), "2048")):
            self.src.write_bytes(canonical(plan))
            self.assertIn(reason, self.invoke("--budget", MAX_CALLS, *flags, status=2))
            self.assertEqual(load(self.src), plan)

    def test_no_flag_keeps_public_output_unchanged(self):
        self.assertEqual(
            self.invoke("--budget", 10, "--json"),
            '{"added": [], "before_per_pass": 10, "budget": 10, "calls_per_pass": 10, "paths": 7, '
            '"removed": [], "saved": false, "single_steps": 5, "total_two_versions_two_passes": 40}\n',
        )
        self.assertEqual(
            self.invoke("--budget", 10),
            "10 calls per build per pass (budget 10), including 5 singles. "
            "40 planned calls across two builds and two passes.\nPreview only. No queries run or files written.\n",
        )
        self.assertNotIn("required", json.loads(self.invoke("--replace", "--budget", 10, "--json")))
