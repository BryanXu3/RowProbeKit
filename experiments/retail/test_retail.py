"""Offline checks on the pinned, recoded retail sample."""

import hashlib
import json
import unittest

from prepare import COMMIT, GROUPS, SHA256
from replay import SEED, describe, evaluate, indexed, trial


class RetailTest(unittest.TestCase):
    def setUp(self):
        self.seed = json.loads(SEED.read_bytes())

    def test_sample_is_minimal_and_disjoint(self):
        self.assertEqual(self.seed["origin"]["commit"], COMMIT)
        self.assertEqual(self.seed["origin"]["sha256"], SHA256)
        license_bytes = SEED.with_name("LICENSE.sierra.txt").read_bytes()
        self.assertEqual(hashlib.sha256(license_bytes).hexdigest(), SHA256["LICENSE"])
        self.assertEqual(self.seed["missing"], [])
        self.assertEqual(len(self.seed["pairs"]), 16)
        users, orders, strata = set(), set(), set()
        for pair in self.seed["pairs"]:
            a, b = pair["orders"]
            for row in (a, b):
                self.assertEqual(set(row), {"order_id", "user_id", "status"})
                self.assertRegex(row["order_id"], r"^order-[0-9]{2}$")
                self.assertRegex(row["user_id"], r"^user-[0-9]{2}$")
                users.add(row["user_id"])
                orders.add(row["order_id"])
            strata.add((a["status"], pair["group"]))
            self.assertEqual(a["status"] != b["status"], pair["group"] == "different")
        self.assertEqual((len(users), len(orders)), (32, 32))
        self.assertEqual(strata, {(s, g) for s in self.seed["states"] for g in GROUPS})

    def test_control_matrix(self):
        results = evaluate(self.seed)
        for pair in self.seed["pairs"]:
            group = pair["group"]
            decision = results[pair["id"]]
            for method in ("snapshot", "field"):
                self.assertEqual(decision[method], "fail" if group == "different" else "pass")
            for method in ("manual-output", "rpk-output"):
                self.assertEqual(decision[method], "fail" if group in ("same", "different") else "pass")
            for method in ("manual-source", "rpk-source"):
                self.assertEqual(decision[method], "pass" if group == "normal" else "fail")
        self.assertEqual(self.seed, json.loads(SEED.read_bytes()))

    def test_collision_has_identical_outputs_but_changes_selected_row(self):
        left, right, report = trial(self.seed, traced=True)
        self.assertEqual(report["summary"]["baseline_calls"], 96)
        self.assertEqual(report["summary"]["candidate_calls"], 96)
        before, after = indexed(left), indexed(right)
        for pair in self.seed["pairs"]:
            if pair["group"] != "collision":
                continue
            key = pair["id"]
            a, b = pair["orders"]
            for event, result in after[key].items():
                self.assertEqual(result["data"], before[key][event]["data"])
                actual = b if event[0] == "base" else a
                self.assertEqual(result["sources"], [actual["order_id"]])

    def test_ui_matches_individual_replay(self):
        pairs = describe(self.seed)
        for observed, pair in zip(pairs, self.seed["pairs"], strict=True):
            self.assertEqual([observed], describe({**self.seed, "pairs": [pair]}))
            for condition, data in observed["checks"].items():
                pick_other = pair["group"] in ("different", "same") or (
                    pair["group"] == "collision" and condition == "base"
                )
                self.assertEqual(data["selected"], int(pick_other))
                self.assertEqual(data["result"], data["values"][data["selected"]])

    def test_no_source_does_not_clear_the_candidate(self):
        _, _, report = trial(self.seed, traced=True, observe_candidate=False)
        self.assertEqual(report["summary"]["candidate"], {"pass": 0, "fail": 8, "review": 8})


if __name__ == "__main__":
    unittest.main()
