"""Fast checks for the preselected paths, counting rules and archived bounded reference."""

import json
import unittest
from unittest.mock import Mock

from experiments.histories import runner
from rowprobekit.history import HistoryTrial


class ReservationStudyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = json.loads((runner.ROOT / "plan.json").read_bytes())
        cls.saved = json.loads((runner.ROOT / "results.json").read_bytes())
        cls.quick = runner.study(quick=True)
        cls.groups = cls.quick["groups"]

    def test_replays_all_budget_controls_and_short_scores(self):
        fixed = self.saved["groups"].copy()
        del fixed["depth_2"], fixed["depth_3"]
        self.assertEqual(self.quick, {**self.saved, "groups": fixed})
        for name in ("cold", "cold_x3", "matched_reset"):
            summary = self.groups[name]["summary"]
            self.assertEqual(summary["faults_found"], ["c04", "c07", "c15"])
            self.assertEqual(summary["gaps_missed"], ["c12"])
        for group in self.saved["groups"].values():
            self.assertEqual(group["summary"]["controls_blocked"], [])
            self.assertEqual(len(group["versions"]), 15)

    def test_identical_positions_with_and_without_shared_state(self):
        trial = HistoryTrial(self.plan)
        aliases = {frozenset(s["request"].items()): s["id"] for s in self.plan["steps"]}
        factory = Mock(side_effect=runner.reference)
        warm, count = runner.capture(trial, "test", factory, aliases, False)
        self.assertEqual((count, factory.call_count), (72, 40))
        factory.reset_mock()
        cold, count = runner.capture(trial, "test", factory, aliases, True)
        self.assertEqual((count, factory.call_count), (72, 72))
        self.assertEqual(cold, warm)
        self.assertEqual(self.groups["short"]["calls"], self.groups["matched_reset"]["calls"])
        self.assertEqual(self.groups["short"]["calls"]["candidates"], 14 * 72 + 54)
        self.assertEqual(self.groups["cold_x3"]["calls"]["candidates"], 15 * 72)

    def test_short_prefixes_and_the_cost_of_discarding_origins(self):
        short, outputs = self.groups["short"], self.groups["outputs_only"]
        self.assertEqual(short["summary"]["faults_missed"], ["c09"])
        self.assertEqual(short["summary"]["gaps_missed"], [])
        self.assertIsNone(short["versions"]["c09"]["shortest"])
        self.assertEqual(short["versions"]["c02"]["first_length"], 3)
        self.assertEqual(short["versions"]["c02"]["shortest"]["prefix"], ["eq-desk", "eq-guest"])
        self.assertEqual(short["versions"]["c13"]["shortest"]["length"], 3)
        self.assertEqual(short["versions"]["c13"]["shortest"]["origin"], "different")
        self.assertEqual(outputs["reuse"], "short")
        self.assertEqual(outputs["calls"], {**short["calls"], "new_calls": 0})
        self.assertEqual(outputs["summary"]["faults_missed"], ["c09", "c13"])
        self.assertEqual(outputs["summary"]["gaps_missed"], ["c03", "c12"])
        self.assertEqual(outputs["versions"]["c06"]["shortest"]["prefix"], ["wq-guest", "eq-guest"])

    def test_broken_control_and_unexecuted_steps_are_not_candidate_evidence(self):
        trial = HistoryTrial(self.plan)
        good = trial.capture("good", runner.reference)
        bad = trial.capture("bad", lambda: lambda _: {"status": "denied"})
        with self.assertRaisesRegex(ValueError, "Reference"):
            runner.describe(trial.assess(bad, good), 72, 72)
        missing = trial.capture("missing", runner.reference)
        missing["runs"][-1]["results"] = []
        with self.assertRaisesRegex(ValueError, "No observed evidence"):
            runner.describe(trial.assess(good, missing), 72, 69)

    def test_archived_exhaustive_counts_account_for_early_stops(self):
        for depth, key in enumerate(("cold", "depth_2", "depth_3"), start=1):
            group = self.saved["groups"][key]
            sizes = range(1, depth + 1)
            limit = 2 * sum(n * 12**n for n in sizes)
            # c08 can continue after 8 of the 12 possible inputs. Later positions
            # only execute when every preceding input was one of those eight.
            actual = 2 * sum(8**i * 12 ** (n - i) for n in sizes for i in range(n))
            self.assertEqual(group["paths_per_pass"], sum(12**n for n in sizes))
            self.assertEqual(group["calls"]["control"], limit)
            self.assertEqual(group["versions"]["c08"]["calls"], actual)
            self.assertEqual(group["calls"]["candidates"], 14 * limit + actual)
            self.assertEqual(group["versions"]["c08"]["shortest"]["reply"], "unavailable")
        pair, triple = self.saved["groups"]["depth_2"], self.saved["groups"]["depth_3"]
        self.assertEqual(pair["summary"]["faults_missed"], ["c09"])
        self.assertEqual(pair["versions"]["c13"]["shortest"]["length"], 2)
        self.assertEqual(triple["summary"]["faults_missed"], [])
        self.assertEqual(triple["versions"]["c09"]["reply_prefix"], ["eq-desk", "eq-desk", "wq-desk"])


if __name__ == "__main__":
    unittest.main()
