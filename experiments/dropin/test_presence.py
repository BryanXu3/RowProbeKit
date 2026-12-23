"""Verify the post-hoc replay separately from the frozen first comparison."""

import json
import unittest
from itertools import product

from experiments.dropin import presence


class PresenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = presence.run()

    def test_budgets_and_scored_inventory(self):
        self.assertEqual(self.data, json.loads(presence.RESULT.read_bytes()))
        self.assertEqual(self.data["scope"], "post_hoc")
        self.assertEqual(self.data["changed_scored"], [])
        for name, count in (("original", 7), ("presence", 11)):
            result = self.data[name]
            self.assertEqual((result["conditions"], result["calls_per_build"]), (count, 2 * count))
            self.assertEqual(
                result["scored"],
                {"count": 19, "matches_truth": 19, "verdicts": {"pass": 5, "fail": 9, "review": 5}},
            )

    def test_only_two_new_conditions_refuse(self):
        old, new = (self.data[k]["c20"] for k in ("original", "presence"))
        self.assertEqual((old["verdict"], new["verdict"]), ("pass", "fail"))
        self.assertEqual(old["findings"], [])
        self.assertEqual(old["target_only"], ["base", "other-01", "other-02", "other-03", "target"])
        self.assertEqual(old["empty_denials"], ["inactive", "unrelated"])
        self.assertEqual(new["target_only"], old["target_only"] + ["without-02", "without-03"])
        failed = ["without-01", "alone"]
        self.assertEqual(new["empty_denials"], failed + old["empty_denials"])
        self.assertEqual(new["findings"], [{"probe": k, "code": "UNEXPECTED_DENIAL"} for k in failed])

    def test_all_eight_subsets(self):
        sweep = self.data["subsets"]
        self.assertEqual((sweep["conditions"], sweep["control_matches"], sweep["c20_denials"]), (8, 8, 4))
        self.assertEqual(sweep["match_iff_present"], ["01"])
        expected = []
        for bits in product((False, True), repeat=3):
            present = [f"{i:02d}" for i, bit in enumerate(bits, 1) if bit]
            expected.append(
                {"present": present, "control": "match", "c20": "match" if bits[0] else "denied"}
            )
        self.assertCountEqual(sweep["outcomes"], expected)

    def test_no_private_values_or_paths(self):
        raw = json.dumps(self.data)
        self.assertNotIn("/", raw)
        with presence.first.module("policy") as policy:
            private = {policy.TABLE, policy.KEY, *policy.ROWS, *policy.CHANGED.values()}
            private.update(v for row in policy.ROWS.values() for v in row.values())
        for token in private:
            self.assertNotIn(json.dumps(token), raw)


if __name__ == "__main__":
    unittest.main()
