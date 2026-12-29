"""Portable checks for the planner and the independent pair oracle."""

import io
import json
import sys
import unittest
from contextlib import redirect_stderr
from itertools import combinations, permutations, product
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from integrations.oscar_page.amounts import coverage_audit as audit
from integrations.oscar_page.amounts import coverage_plan as plan
from integrations.oscar_page.amounts import coverage_study as study


class PlannerTests(unittest.TestCase):
    def test_maps_against_whole_page_enumeration(self):
        for values in ([], [7], [7, 7, 8, 7], [7, 8, 8, 7, 7], [3, 3, 3, 3]):
            original = tuple(range(len(values)))
            for model in plan.MODELS:
                pool = (
                    permutations(original)
                    if model == "permutation"
                    else product(original, repeat=len(values))
                )
                expected = {
                    m
                    for m in pool
                    if m != original and all(values[i] == values[j] for i, j in enumerate(m))
                }
                actual = list(plan.assignments(values, model))
                self.assertEqual(set(actual), expected)
                self.assertEqual(len(actual), len(expected))
                self.assertEqual(len(actual), plan.count(plan.groups(values), model))

    def test_minimum_and_constructive_witness_for_every_subset(self):
        for values in ([], [1], [2, 1, 1, 2], [1, 3, 3, 3, 1]):
            for model, loss in product(plan.MODELS, (False, True)):
                maps = set(plan.assignments(values, model))
                winners = []
                for n in range(len(values) + 1):
                    for watched in combinations(range(len(values)), n):
                        misses = [m for m in maps if sum(m[i] != i for i in watched) <= int(loss)]
                        example = plan.counterexample(values, watched, model, one_loss=loss)
                        if misses:
                            actual, lost = example
                            self.assertIn(actual, misses)
                            self.assertTrue(lost is None or loss and lost in watched)
                            self.assertTrue(all(actual[i] == i for i in watched if i != lost))
                        else:
                            self.assertIsNone(example)
                            winners.append(watched)
                best = plan.minimum(values, model, one_loss=loss)
                if winners:
                    self.assertIn(best, winners)
                    self.assertEqual(len(best), len(winners[0]))
                else:
                    self.assertIsNone(best)

    def test_allocation_attains_every_score(self):
        faults = [[{0, 1}, {2, 3}, {0, 1, 2, 3}], [], [{1, 2}]]
        for loss, curve in ((False, [0, 2, 3, 4, 4, 4, 4]), (True, [0, 0, 2, 2, 3, 3, 4])):
            picks = plan.allocate(faults, one_loss=loss)
            self.assertEqual([score for score, _ in picks], curve)
            for budget, (score, probes) in enumerate(picks):
                self.assertEqual(sum(map(len, probes)), budget)
                self.assertEqual(
                    score,
                    sum(
                        len(changed.intersection(slots)) > int(loss)
                        for page, slots in zip(faults, probes, strict=True)
                        for changed in page
                    ),
                )

    def test_input_bounds_and_explicit_limits(self):
        with self.assertRaises(ValueError):
            plan.groups([True, 1])
        with self.assertRaises(ValueError):
            next(plan.assignments([5] * 20, "permutation"))
        with self.assertRaises(ValueError):
            next(plan.assignments([5, 5], "unknown"))
        with self.assertRaises(ValueError):
            plan.counterexample([5, 5], [0, -1], "reuse")
        with self.assertRaises(ValueError):
            plan.frontier([[set(range(17))]])

    def test_snapshot_and_all_optima(self):
        report = json.loads(audit.OUTPUT.read_bytes())
        audit.validate(report)
        for model, expected in report["models"].items():
            faults = []
            for _, pairs in audit.census():
                values = list(range(pairs)) * 2
                faults.append(
                    [{i for i, j in enumerate(m) if i != j} for m in plan.assignments(values, model)]
                )
            self.assertEqual(plan.frontier(faults), expected["best"])
            self.assertEqual(plan.frontier(faults, one_loss=True), expected["best_after_loss"])

    def test_malformed_or_private_fields_are_rejected(self):
        report = json.loads(audit.OUTPUT.read_bytes())
        with patch.object(audit, "expected", return_value=audit.expected()):
            for wrong in (False, 1, None):
                report["models"]["permutation"]["best_after_loss"][0] = wrong
                with self.assertRaises(ValueError):
                    audit.validate(report)
            report = json.loads(audit.OUTPUT.read_bytes())
            report["ledger"]["source_map"] = []
            with self.assertRaises(ValueError):
                audit.validate(report)

    def test_error_messages_are_aggregate_only(self):
        stderr = io.StringIO()
        with (
            patch.object(sys, "argv", ["coverage_study.py"]),
            patch.object(study, "measure", side_effect=RuntimeError("private-input")),
            redirect_stderr(stderr),
        ):
            self.assertEqual(study.main(), 2)
        self.assertNotIn("private-input", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
