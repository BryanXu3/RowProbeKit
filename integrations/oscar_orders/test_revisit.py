"""Offline invariants for the post-hoc check. Use revisit --check for live Oscar queries."""

import unittest
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from itertools import product
from pathlib import Path
from unittest.mock import patch

from integrations.oscar_orders import revisit
from integrations.oscar_orders.business import Sample, asset


class Ledger:
    def __init__(self, sample):
        self.bills = sample.bills
        self.lookups = self.selects = 0

    def lookup(self, buyer, rank):
        self.lookups += 1
        self.selects += 1
        row = self.bills[buyer][rank - 1]
        return row["order"], row["pence"]


class RevisitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sample = Sample()
        cls.pair = cls.sample.pair("regular", 1)
        cls.archive = asset("revisit.json")

    def test_exact_cartesian_product_with_repeated_controls_only(self):
        ids = ["".join(t) for t in product("AB", "12", "FD")]
        observed = Counter()
        for trial in revisit.batches(self.pair):
            self.assertEqual(trial.paths[:8], tuple((alias,) for alias in ids))
            self.assertLessEqual(len(trial.paths), 2048)
            self.assertLessEqual(trial.calls_per_pass, 6144)
            observed.update(trial.paths)
        expected = Counter({p: 3 if n == 1 else 1 for n in range(1, 5) for p in product(ids, repeat=n)})
        self.assertEqual(observed, expected)

    def test_offline_replay_matches_all_archived_aggregates(self):
        shop = Ledger(self.sample)
        self.assertEqual(revisit.evaluate(self.sample, shop), self.archive)
        self.assertTrue(self.archive["post_hoc"])
        self.assertEqual(self.archive["passes"], 2)
        self.assertEqual(shop.lookups, 2 * (15056 + 24 + 16 + 12 * (64 + 24 + 24)))
        for plans in asset("plans.json")["groups"].values():
            original = plans["88"]["summary"]["full"]
            self.assertEqual(len(original["found"]), 8)
            self.assertEqual(original["missed"], ["v06"])

    def test_unique_denominators_and_actual_costs(self):
        sweep = self.archive["regular_pair_1"]
        self.assertEqual((sweep["unique_paths"], sweep["batches"]), (4680, 3))
        self.assertEqual(sweep["shortest"], list(revisit.FIXED))
        for n in range(1, 5):
            row = sweep["by_length"][str(n)]
            self.assertEqual(row["paths"], 8**n)
            for mode in ("reply", "full"):
                self.assertEqual(row[f"v06_{mode}_fail"], 8 if n == 4 else 0)
                self.assertEqual(row[f"v12_{mode}_fail"], 0)
        # Each of four allowed reads causes one SELECT per path containing it, per pass.
        cost = sweep["cost"]
        selects = 2 * (3 * 4 + sum(4 * (8**n - 7**n) for n in range(2, 5)))
        self.assertEqual(cost["v06_selects"], selects)
        self.assertEqual(cost["v12_selects"], selects)
        self.assertEqual(cost["cold_calls_per_version"], 48)
        self.assertEqual(cost["multi_step_calls_per_version"], 36096)

    def test_known_examples_with_both_final_steps_and_resets(self):
        replay = self.archive["independent_replay"]
        for mode, first_difference in (("reset_each_step", 0), ("continuous", 4)):
            data = replay[mode]
            self.assertEqual(data["cold"]["paths"], 8)
            self.assertEqual(data["cold"]["v06_full_fail"], 0)
            self.assertEqual(len(data["examples"]), 2)
            for row, last in zip(data["examples"], ("A1F", "A2F"), strict=True):
                self.assertEqual(row["path"], ["A1F", "A2F", "A1F", last])
                self.assertEqual(row["first_difference"], first_difference)
                self.assertEqual(row["v06_full_fail"], int(first_difference > 0))
                self.assertEqual(row["v12_full_fail"], 0)

    def test_replay_tracks_equal_amounts_within_the_first_buyer(self):
        for group, pairs in (("regular", 64), ("matched", 24), ("rotated", 24)):
            data = self.archive["groups"][group]
            self.assertEqual(data["pairs"], pairs)
            self.assertEqual(data["cold"]["paths"], 8 * pairs)
            row = data["continuous"]
            self.assertEqual(row["paths"], pairs)
            distinct = sum(
                len({bill["pence"] for bill in self.sample.pair(group, i)[0]}) == 2
                for i in range(1, pairs + 1)
            )
            self.assertEqual(row["v06_reply_fail"], distinct)
            self.assertEqual(row["v06_full_fail"], pairs)
            self.assertEqual(row["v12_reply_fail"] + row["v12_full_fail"], 0)

    def test_disagreement_between_attempts_is_not_a_second_observation(self):
        capture = revisit.capture

        def change_second_pass(*args):
            log, cost = capture(*args)
            if log["build"] == "v06":
                log["runs"][-1]["results"][-1]["data"]["pence"] += 1
            return log, cost

        with patch.object(revisit, "capture", side_effect=change_second_pass):
            with self.assertRaisesRegex(ValueError, "Passes disagree"):
                revisit.confirm(self.pair, Ledger(self.sample))

    def test_cli_rejects_existing_files_and_hides_private_errors(self):
        stderr, stdout = StringIO(), StringIO()
        with patch.object(Sample, "open", side_effect=RuntimeError("PRIVATE")) as start:
            with redirect_stderr(stderr), redirect_stdout(stdout):
                self.assertEqual(revisit.main(["--write", __file__]), 2)
                start.assert_not_called()
                self.assertEqual(revisit.main(["--demo"]), 2)
                with self.assertRaises(SystemExit):
                    revisit.main(["--check", "PRIVATE"])
        self.assertNotIn("PRIVATE", stderr.getvalue())
        self.assertNotIn(str(Path(__file__).resolve()), stderr.getvalue())
        self.assertEqual(stdout.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
