"""Fast offline checks for PLANS.md. Run the module's --check for all 64 matched orders."""

import unittest

from integrations.oscar_orders.business import CODES, Sample, asset
from integrations.oscar_orders.permutations import (
    ORDERS,
    change,
    check_original,
    evaluate,
    matched,
    scheduled,
)
from integrations.oscar_orders.plans import BUDGETS


class OrderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sample = Sample()
        cls.pair = cls.sample.pair("regular", 1)
        cls.truth = asset("truth.json")
        cls.results = asset("permutations.json")

    def test_fixed_order_and_random_draw(self):
        trial = scheduled(self.pair, 22, 0)
        self.assertEqual(
            [path[0] for path in trial.paths[:8]], ["A1D", "B2F", "A1F", "B1F", "A2F", "A2D", "B2D", "B1D"]
        )
        control = matched(trial, 0)
        self.assertEqual(control.paths[8], ("B1D", "B2F", "A2D", "A1F"))
        self.assertEqual(control.paths[9], ("B1D", "B1D", "B2F"))
        self.assertEqual(matched(trial, 0).digest, control.digest)
        self.assertNotEqual(matched(trial, 1).digest, control.digest)

    def test_original_and_first_matched_order(self):
        archive = asset("plans.json")["groups"]["regular"]
        pairs = len(self.sample.cohorts["regular"])
        for budget in BUDGETS:
            with self.subTest(budget=budget):
                original = scheduled(self.pair, budget)
                summary, verdicts = evaluate(original, self.pair, self.truth)
                self.assertEqual(summary, self.results["budgets"][str(budget)]["original"])
                live = archive[str(budget)]
                check_original(original, summary, verdicts, live, pairs)
                live["versions"]["v01"]["counts"]["full_" + verdicts["v01"]] -= 1
                with self.assertRaisesRegex(ValueError, "Oscar verdict"):
                    check_original(original, summary, verdicts, live, pairs)

                trial = scheduled(self.pair, budget, 0)
                control = matched(trial, 0)
                self.assertEqual(control.paths[:8], trial.paths[:8])
                self.assertEqual(list(map(len, trial.paths)), list(map(len, control.paths)))
                for plan in (trial, control):
                    self.assertEqual(plan.calls_per_pass, budget)
                    self.assertEqual(len(plan.paths), len(set(plan.paths)))
                    row, versions = evaluate(plan, self.pair, self.truth)
                    self.assertEqual(set(versions), set(CODES))
                    self.assertEqual(len(row["found"]) + len(row["missed"]), 9)
                    self.assertEqual(row["flagged_good"], [])
                    self.assertEqual(row["gaps_found"], row["review"])

    def test_replaced_findings_are_visible_even_if_total_is_unchanged(self):
        delta = change([{"a", "b"}, {"a"}, {"b"}], [{"b"}, {"c"}, {"a", "b"}])
        self.assertEqual(delta, {"lost_by_version": {"a": 2}, "orders_with_fewer_found": 1})

    def test_histograms_reconcile(self):
        self.assertEqual(self.results["orders_per_arm"], len(ORDERS))
        for budget in BUDGETS:
            row = self.results["budgets"][str(budget)]
            self.assertEqual(row["calls_per_plan"]["candidates"], 2 * budget * len(CODES))
            self.assertEqual(sum(row["paired_more_found"].values()), len(ORDERS))
            for arm in ("scheduler", "random"):
                dist = row[arm]
                for histogram in dist["histograms"].values():
                    self.assertEqual(sum(histogram.values()), len(ORDERS))
                counts = dist["histograms"]["found"]
                self.assertEqual(dist["found_total"], sum(int(k) * v for k, v in counts.items()))
                self.assertEqual(dist["found_total"], sum(dist["found_by_version"].values()))
                self.assertEqual(dist["found_min"], min(map(int, counts)))
                self.assertEqual(dist["found_max"], max(map(int, counts)))


if __name__ == "__main__":
    unittest.main()
