"""Check the post-hoc extensions independently of the prefix generator."""

import json
import unittest
from copy import deepcopy
from unittest.mock import patch

from experiments.histories import followup, runner
from rowprobekit import HistoryTrial, load


class FollowupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = followup.run()
        cls.groups = cls.result["groups"]
        cls.plan = load(runner.ROOT / "plan.json")

    def test_check_inputs_before_planning_or_measurement(self):
        with (
            patch.object(runner, "verify_inputs", side_effect=ValueError("Changed input")),
            patch.object(followup, "load") as read,
            patch.object(runner, "measure") as measure,
            self.assertRaisesRegex(ValueError, "Changed input"),
        ):
            followup.run()
        read.assert_not_called()
        measure.assert_not_called()

    def test_each_arm_appends_only_the_eight_expected_triples_in_step_order(self):
        self.assertEqual(self.groups["short"]["plan_sha256"], HistoryTrial(self.plan).digest)
        reads = [s for s in self.plan["steps"] if not s.get("deny")]
        for field in ("office", "ref"):
            extra = [
                [a["id"], a["id"], b["id"]]
                for a in reads
                for b in reads
                if {k for k, v in a["request"].items() if v != b["request"][k]} == {field}
            ]
            self.assertEqual(len(extra), 8)
            expected = HistoryTrial({**self.plan, "paths": self.plan["paths"] + extra})
            self.assertEqual(self.groups[field]["plan_sha256"], expected.digest)
            for name, group in self.groups.items():
                coverage = group["repeat_plan"][field]
                self.assertEqual(coverage["first_missing"], None if name == field else extra[0])
                self.assertEqual(coverage["unscheduled"], 0 if name == field else 8)

    def test_only_office_changes_c09_and_the_original_stays_separate(self):
        self.assertEqual(self.result["scope"], "post_hoc")
        archived = load(runner.ROOT / "results.json")["groups"]["short"]
        self.assertEqual(self.groups["short"]["c09"], archived["versions"]["c09"])
        self.assertEqual(self.groups["ref"]["verdict_changes"], {})
        self.assertEqual(self.groups["ref"]["c09"]["verdict"], "pass")
        target = self.groups["office"]
        self.assertEqual(target["verdict_changes"], {"c09": {"before": "pass", "after": "fail"}})
        self.assertEqual(
            target["c09"]["shortest"],
            {
                "length": 3,
                "prefix": ["ep-desk", "ep-desk", "wp-desk"],
                "reply": "match",
                "origin": "different",
            },
        )
        self.assertEqual(target["c09"]["reply_prefix"], ["eq-desk", "eq-desk", "wq-desk"])

    def test_equal_actual_cost_including_interrupted_paths(self):
        short = self.groups["short"]
        self.assertEqual(short["calls_below_schedule"], {"c08": 54})
        for name in ("office", "ref"):
            group = self.groups[name]
            # c08 stops immediately on four west starts. All four east starts reach step three.
            interrupted = 54 + 2 * (4 * 1 + 4 * 3)
            self.assertEqual(group["calls_below_schedule"], {"c08": interrupted})
            self.assertEqual(group["calls"]["candidates"], 14 * 120 + interrupted)
            self.assertEqual(group["extra_calls_vs_short"], {"candidates": 704, "control": 48})

    def test_check_rejects_cost_drift(self):
        followup.verify(self.result)
        changed = deepcopy(self.result)
        changed["groups"]["ref"]["calls"]["candidates"] += 1
        with self.assertRaisesRegex(ValueError, "actual costs"):
            followup.verify(changed)

    def test_json_omits_private_inputs(self):
        text = json.dumps(self.result)
        for key in ("request", "expect", "sources", "data", "runs", "results", "state", "bay"):
            self.assertNotIn(json.dumps(key), text)
        for step in self.plan["steps"]:
            for token in [*step["request"].values(), *step.get("sources", [])]:
                self.assertNotIn(json.dumps(token), text)


if __name__ == "__main__":
    unittest.main()
