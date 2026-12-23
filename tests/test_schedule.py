"""Local standard-library checks for the budgeted history scheduler."""

import copy
import json
import os
import subprocess
import sys
import unittest
from itertools import product
from unittest.mock import patch

from rowprobekit.history import HistoryTrial
from rowprobekit.history_coverage import history_coverage
from rowprobekit.history_spec import MAX_CALLS, MAX_PATHS, MAX_PLAN_BYTES, PLAN
from rowprobekit.schedule import _geometry, _words, schedule_history
from rowprobekit.spec import InputError, canonical


def _plan(requests, denied=()):
    return {
        "format": PLAN,
        "name": "synthetic",
        "steps": [
            {
                "id": f"s{i}",
                "request": query,
                **({"deny": True} if i in denied else {"expect": {"data": [i]}}),
            }
            for i, query in enumerate(requests)
        ],
        "depth": 1,
    }


def _grid(dims=3, denied=(3, 7)):
    return _plan(
        [{str(i): v for i, v in enumerate(values)} for values in product((0, 1), repeat=dims)],
        denied,
    )


class ScheduleTests(unittest.TestCase):
    def checked(self, plan, budget):
        before = copy.deepcopy(plan)
        result = schedule_history(plan, budget=budget)
        trial = HistoryTrial(result)
        self.assertEqual(plan, before)
        self.assertEqual(result["steps"], before["steps"])
        self.assertEqual(result["name"], before["name"])
        ids = [step["id"] for step in plan["steps"]]
        cold, warm = trial.paths[: len(ids)], trial.paths[len(ids) :]
        self.assertEqual(cold, tuple((i,) for i in ids))
        self.assertLessEqual(trial.calls_per_pass, budget)
        self.assertLessEqual(len(trial.paths), MAX_PATHS)
        self.assertLessEqual(len(canonical(result)), MAX_PLAN_BYTES)
        self.assertEqual(len(warm), len(set(warm)))
        prefixes = {p[:k] for p in warm for k in range(2, len(p))}
        self.assertTrue(prefixes.isdisjoint(warm))
        self.assertTrue(all(2 <= len(p) <= 4 for p in warm))
        return result

    def test_tight_budget_exercises_both_directions_and_distinct_cold_prefixes(self):
        plan = _grid()
        trial = HistoryTrial(self.checked(plan, 22))
        self.assertEqual(trial.calls_per_pass, 22)
        coverage = history_coverage(trial)["families"]
        for family in ("reuse", "switch", "repeat", "return", "revoke", "restore"):
            self.assertGreater(coverage[family]["scheduled"], 0, family)
        requests = {s["id"]: s["request"] for s in plan["steps"]}
        changed = set()
        for path in trial.paths:
            for x, y in zip(path, path[1:], strict=False):
                delta = [k for k in requests[x] if requests[x][k] != requests[y][k]]
                if len(delta) == 1:
                    changed.update(delta)
        self.assertEqual(changed, set(requests["s0"]))
        self.assertTrue(any(len(p) == 4 for p in trial.paths))

    def test_old_schedule_is_discarded_and_the_copy_is_independent(self):
        plan = _grid()
        plan["depth"] = 2
        result = self.checked(plan, 22)
        alt = copy.deepcopy(plan)
        del alt["depth"]
        alt["paths"] = [["s7"] * 8]
        self.assertEqual(result, self.checked(alt, 22))
        self.assertNotIn("depth", result)
        result["steps"][0]["expect"]["data"].append("extra")
        result["steps"][1]["request"]["0"] = 2
        self.assertNotEqual(result["steps"][0], plan["steps"][0])
        self.assertNotEqual(result["steps"][1], plan["steps"][1])

    def test_selection_ignores_payloads_names_and_value_labels(self):
        plan = _grid()
        expected = self.checked(plan, 26)["paths"]
        alt = copy.deepcopy(plan)
        alt["name"] = "different"
        ids = {}
        for i, step in enumerate(alt["steps"]):
            alias = f"r{90 - i}"
            ids[step["id"]] = alias
            step["id"] = alias
            step["request"] = {"z" + k: ["renamed", bool(v)] for k, v in reversed(step["request"].items())}
            if "expect" in step:
                step["expect"] = {"other": i % 2}
                step["sources"] = ["label"]
        actual = self.checked(alt, 26)["paths"]
        self.assertEqual(actual, [[ids[x] for x in path] for path in expected])

    def test_partial_and_nested_fields_use_strict_json_equality(self):
        plan = _plan(
            [
                {},
                {"x": None},
                {"x": False},
                {"x": 0},
                {"x": [True, 0]},
                {"x": [0, True]},
                {"x": {"a": 1, "b": 2}},
                {"x": {"b": 2, "a": 1}, "y": 1},
            ],
            denied=(0, 2),
        )
        changes, directions = _geometry(plan["steps"])
        self.assertEqual(changes[0, 1], changes[2, 3])
        self.assertEqual(changes[0, 1], changes[4, 5])
        self.assertNotEqual(changes[0, 1], changes[6, 7])
        self.assertEqual(changes[6, 7].bit_count(), 1)
        self.assertNotEqual(directions[2, 3], directions[3, 2])
        self.checked(plan, 31)

    def test_budget_boundaries_sparse_and_mostly_denied_inputs(self):
        for denied in ((), range(1, 8), range(8)):
            plan = _grid(denied=denied)
            for extra in (0, 1, 2, 3, 4, 5, 6, 9, 14, 25):
                with self.subTest(denied=denied, extra=extra):
                    paths = self.checked(plan, 8 + extra)["paths"]
                    self.assertEqual(bool(paths), extra >= 2)
        for n in (2, 3, 6, 9):
            self.checked(_plan([{str(i): i} for i in range(n)], (0,)), n + 14)
        for extra in (0, 1, 2, 3, 4, 5, 9):
            paths = self.checked(_plan([{}], (0,)), 1 + extra)["paths"]
            expected = [["s0"] * min(extra, 4)] if extra >= 2 else []
            self.assertEqual(paths, expected)

    def test_invalid_budgets_and_malformed_inputs(self):
        for budget in (-1, 0, 7, True, 8.0, "8", MAX_CALLS + 1):
            with self.assertRaises(InputError):
                schedule_history(_grid(), budget=budget)
        with self.assertRaises(InputError):
            schedule_history(_plan([{}]), budget=True)
        missing = _grid()
        del missing["steps"][2]["request"]
        for plan in (_plan([]), _plan([{}, {}]), missing):
            with self.assertRaises(InputError):
                schedule_history(plan, budget=22)

    def test_real_budget_upper_bound_and_bounded_candidate_pool(self):
        plan = _grid(5, range(0, 32, 3))
        steps = plan["steps"]
        changes, _ = _geometry(steps)
        candidates = list(_words(32, changes, ["deny" in s for s in steps]))
        self.assertLessEqual(len(candidates), 3 * 32 + 37 * 32 * 31)
        self.assertEqual(len(candidates), len(set(candidates)))
        result = self.checked(plan, MAX_CALLS)
        self.assertGreater(len(result["paths"]), 1000)
        with patch("rowprobekit.schedule.MAX_PATHS", 10):
            self.assertEqual(len(self.checked(_grid(), 100)["paths"]), 2)

    def test_byte_limit_including_separators_and_shorter_depth_form(self):
        for room in (0, 1, 11, 12, 13, 24, 25, 38):
            plan = _plan([{"x": 1}, {"x": 2}])
            plan["steps"][0]["expect"] = {"pad": "雪"}
            plan["steps"][0]["expect"]["pad"] += "a" * (MAX_PLAN_BYTES - len(canonical(plan)) - room)
            result = self.checked(plan, 100)
            if room == 0:
                self.assertEqual(result["depth"], 1)
            else:
                self.assertEqual(bool(result["paths"]), room >= 12)
        plan = _grid(5, range(0, 32, 3))
        for step in plan["steps"]:
            step["id"] = step["id"].ljust(48, "x")
        result = self.checked(plan, MAX_CALLS)
        self.assertGreater(len(canonical(result)), MAX_PLAN_BYTES - 300)

    def test_hash_seeds(self):
        command = (
            "import json, sys; from rowprobekit.schedule import schedule_history; "
            "print(json.dumps(schedule_history(json.load(sys.stdin), budget=43)['paths']))"
        )
        plan = json.dumps(_grid(), ensure_ascii=True).encode()
        answers = [
            subprocess.check_output(
                [sys.executable, "-B", "-c", command],
                input=plan,
                env={**os.environ, "PYTHONHASHSEED": seed, "PYTHONPATH": os.pathsep.join(sys.path)},
            )
            for seed in ("1", "37", "123456")
        ]
        self.assertEqual(len(set(answers)), 1)


if __name__ == "__main__":
    unittest.main()
