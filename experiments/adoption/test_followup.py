"""Check the post-hoc result against the frozen study and the fixture semantics."""

import json
import unittest

from experiments.adoption import followup, replay


class FollowupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = followup.run()
        cls.scenarios = {row["id"]: row for row in cls.report["scenarios"]}

    def test_first_study_stays_separate(self):
        stored = json.loads(followup.RESULT.read_bytes())
        self.assertEqual(replay._freeze(self.report), replay._freeze(stored))
        self.assertEqual(self.report["scope"], "post_hoc")
        self.assertEqual(self.report["first_run"], {"eligible": 15, "outside": 1, "r08_outside": True})
        self.assertEqual(self.report["focus"], "reader-north/base")
        self.assertEqual(self.report["calls_per_build"], 48)
        self.assertEqual(self.report["rounds_per_condition"], 2)
        first = json.loads(replay.RESULT.read_bytes())
        for build in ("r08", "r16"):
            for grader in ("kit", "plain"):
                original = self.scenarios["original"][build][grader]
                prior = first["builds"][build][grader]
                self.assertEqual(original, {k: prior[k] for k in ("decision", "locations")})

    def test_one_new_ticket_only_in_reader_north_base(self):
        plan, _, _ = replay._components()
        policy = plan()
        for slot, change in ((0, False), (1, False), (0, True)):
            edited = followup._insert(policy, 0, slot, change=change)
            case, world = followup._focus(edited)
            rows = world["fixture"]["rows"]
            extra = rows.pop(slot)
            self.assertEqual(edited, plan())
            self.assertEqual(policy, plan())
            target = next(row for row in rows if row["token"] == case["record"])
            self.assertNotIn(extra["token"], {r["token"] for r in rows})
            self.assertNotIn((extra["site"], extra["ticket"]), {(r["site"], r["ticket"]) for r in rows})
            changed = {key for key in target if target[key] != extra[key]}
            self.assertEqual(changed, {"ticket", "token"} | ({"ready"} if change else set()))

    def test_full_projection_and_localization(self):
        self.assertEqual(list(self.scenarios), ["original", "same_after", "same_before", "changed_before"])
        for name, row in self.scenarios.items():
            for build in ("r08", "r16"):
                wrong = build == "r08" and name in ("same_before", "changed_before")
                expected = {
                    "decision": "fail" if wrong else "pass",
                    "locations": ["reader-north/base"] if wrong else [],
                }
                self.assertEqual(
                    row[build],
                    {
                        "reply_matches": not (wrong and name == "changed_before"),
                        "picked_added": wrong,
                        "picked_target": not wrong,
                        "plain": expected,
                        "kit": expected,
                    },
                )

    def test_order_depends_on_first_matching_row(self):
        sweep = self.report["same_value_sweep"]
        self.assertEqual(sweep["original_target_index"], 0)
        self.assertEqual(sweep["placements"], 20)
        self.assertEqual(len(sweep["slots_zero_based"]), 4)
        plan, _, _ = replay._components()
        orders = set()
        for index, group in enumerate(sweep["slots_zero_based"]):
            self.assertEqual(group["target_index_before_insert"], index)
            self.assertEqual(group["same_before"], list(range(index + 1)))
            self.assertEqual(group["same_after"], list(range(index + 1, 5)))
            for slot in range(5):
                _, world = followup._focus(followup._insert(plan(), index, slot))
                orders.add(tuple(row["token"] for row in world["fixture"]["rows"]))
        self.assertEqual(len(orders), sweep["placements"])

    def test_missing_or_disagreeing_repeats_cannot_be_collapsed(self):
        plan, observe, _ = replay._components()
        policy = plan()
        snapshot = observe(policy, "r08")
        second = next(
            c
            for c in snapshot["calls"]
            if (c["case"], c["world"], c["round"]) == ("reader-north", "base", 2)
        )
        second["reply"]["ready"] = 0  # Must remain distinct from false.
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            followup._evidence(policy, snapshot)
        snapshot["calls"].remove(second)
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            followup._evidence(policy, snapshot)


if __name__ == "__main__":
    unittest.main()
