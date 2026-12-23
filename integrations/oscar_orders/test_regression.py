"""Explicit reproductions stay separate from automatic discovery scores."""

import unittest

from integrations.oscar_orders.adapter import make_trial
from integrations.oscar_orders.business import COHORTS, Sample, asset, capture
from integrations.oscar_orders.permutations import evaluate
from integrations.oscar_orders.regression import ARMS, BUDGET, REQUIRED, retained
from rowprobekit import HistoryTrial, extend_schedule
from scripts.shop_pages import Ledger


class Maintenance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sample = Sample()
        cls.truth = asset("truth.json")

    def test_old_paths_are_unchanged_and_new_paths_fit(self):
        pair = self.sample.pair("regular", 1)
        original = make_trial(pair)
        for mode in ARMS:
            after = retained(pair, mode)
            self.assertEqual(after.calls_per_pass, BUDGET)
            self.assertEqual(after.paths[: len(original.paths)], original.paths)
            if mode == "pinned":
                self.assertEqual(after.paths[len(original.paths) :], REQUIRED)
                longer = HistoryTrial(extend_schedule(after.plan, budget=44))
                self.assertEqual(longer.paths[: len(after.paths)], after.paths)

    def test_recovery_and_revisit_are_reproduced_in_all_groups(self):
        for group in COHORTS:
            pair = self.sample.pair(group, 1)
            results, _ = evaluate(retained(pair, "pinned"), pair, self.truth)
            old, _ = evaluate(make_trial(pair), pair, self.truth)
            # Reusing the latest order after the detail lookup also exposes v14.
            self.assertEqual(set(results["found"]), set(old["found"]) | {"v05", "v06", "v14"})
            self.assertEqual(results["missed"], ["v13"])
            self.assertEqual(results["gaps_found"], old["gaps_found"])
            self.assertFalse(results["flagged_good"])

    def test_recovery_for_tied_orders_requires_more_than_a_reply(self):
        trial = retained(self.sample.pair("matched", 1), "pinned")
        ledger = Ledger(self.sample)
        before, _ = capture(trial, "reference", ledger, False)
        after, _ = capture(trial, "v05", ledger, False)
        both = trial.assess_both(before, after)
        self.assertEqual(both["full"]["verdict"], "fail")
        self.assertEqual(both["reply"]["verdict"], "pass")
        self.assertEqual(both["full"]["paths"][-2]["path"], list(REQUIRED[0]))

    def test_unrecognized_strategy_is_not_silently_replaced(self):
        with self.assertRaises(ValueError):
            retained(self.sample.pair("regular", 1), "other")
