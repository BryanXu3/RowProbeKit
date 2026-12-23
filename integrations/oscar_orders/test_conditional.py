"""Small exact enumerations and archive checks. Run conditional --check for the full sweep."""

import unittest
from fractions import Fraction
from itertools import combinations, product

from integrations.oscar_orders import conditional as study
from integrations.oscar_orders.adapter import make_trial
from integrations.oscar_orders.business import CODES, Sample, asset
from integrations.oscar_orders.permutations import evaluate, matched, scheduled
from rowprobekit import HistoryTrial, canonical


class ExpectationTests(unittest.TestCase):
    def test_direct_enumeration_of_all_joint_draws(self):
        # Two cold controls, then two of four FF and one of three FD paths.
        # "both" can fail in either stratum. "cold" is already found in the singleton set.
        cold = [("aF",), ("dD",)]
        ff = list(product(("aF", "bF"), repeat=2))
        fd = [("aF", "dD"), ("bF", "dD"), ("aF", "eD")]
        hits = {
            "both": {ff[0], fd[1]},
            "cold": {cold[0]},
            "none": set(),
            "forced": set(ff[1:]),
        }
        paths = cold + ff + fd
        table = {p: {v: "fail" if p in bad else "pass" for v, bad in hits.items()} for p in paths}
        cases = [
            (
                study.authorization,
                {"F": 1, "D": 1, "FF": 2, "FD": 1},
                (combinations(ff, 2), combinations(fd, 1)),
            ),
            (lambda p: str(len(p)), {"1": 2, "2": 3}, (combinations(ff + fd, 3),)),
        ]
        for key, draws, selections in cases:
            with self.subTest(draws=draws):
                result = study.expected(study.strata(table, hits, key), draws)
                plans = [set(cold).union(*groups) for groups in product(*selections)]
                for version, bad in hits.items():
                    found = sum(bool(plan & bad) for plan in plans)
                    self.assertEqual(result[version], Fraction(found, len(plans)))
                allowed = sum(sum(s.endswith("F") for p in plan for s in p) for plan in plans)
                transitions = sum(len(plan.intersection(ff)) for plan in plans)
                self.assertEqual(result["allowed"], Fraction(allowed, len(plans)))
                self.assertEqual(result["ff"], Fraction(transitions, len(plans)))

    def test_overlapping_transitions_and_invalid_draw(self):
        self.assertEqual(study.exposure(("A1F", "A2F", "B1F", "B1D")), (3, 2))
        self.assertEqual(study.exposure(("A1F", "A1D", "B2F")), (2, 0))
        pools = study.strata({("A1F",): {"a": "review"}}, ["a"], study.authorization)
        self.assertEqual(study.expected(pools, {"F": 1})["a"], 0)
        with self.assertRaisesRegex(ValueError, "Invalid sample size"):
            study.expected(pools, {"F": 2})

    def test_round_after_summing_exact_probabilities(self):
        row = dict.fromkeys(("a", "b", "c"), Fraction(1, 3))
        summary = study.means([dict(row, allowed=2, ff=0)], row)
        self.assertEqual(summary["mean_found"], "1.000000")
        self.assertEqual(summary["by_version"]["a"], "0.333333")
        self.assertEqual(study.decimal(Fraction(1, 2_000_000)), "0.000000")
        self.assertEqual(study.decimal(Fraction(3, 2_000_000)), "0.000002")


class ConditionalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pair = Sample().pair("regular", 1)
        cls.truth = asset("truth.json")
        cls.faults = [code for code in CODES if cls.truth[code]["kind"] == "fail"]
        cls.archive = asset("conditional.json")

    def test_single_plan_replay_matches_direct_handlers(self):
        # Capture the two concrete schedules and the one changed final step in CONDITIONAL.md.
        trial = scheduled(self.pair, 44, 1)
        control = matched(trial, 1)
        same, changed = ("B1F", "B2D", "B1F"), ("B1F", "B2D", "A1F")
        self.assertIn(same, trial.paths)
        self.assertEqual(study.authorization(same), study.authorization(changed))
        paths = sorted(set(trial.paths[8:]) | set(control.paths[8:]) | {changed})
        plan = {**make_trial(self.pair).plan, "paths": list(map(list, paths))}
        table = study.path_table(self.pair, [HistoryTrial(plan)])
        self.assertEqual(table[same]["v05"], "pass")
        self.assertEqual(table[changed]["v05"], "fail")
        self.assertEqual(self.archive["strata"]["authorization"]["FDF"]["bad"]["v05"], 48)
        for t in (trial, control):
            summary, verdicts = evaluate(t, self.pair, self.truth)
            counts, received = study.observed(t.paths, table, self.faults)
            self.assertEqual(received, verdicts)
            self.assertEqual(sum(counts[code] for code in self.faults), len(summary["found"]))
            self.assertEqual(verdicts["v09"], "review")

    def test_population_and_strata(self):
        canonical(self.archive)
        self.assertTrue(self.archive["post_hoc"])
        self.assertEqual(self.archive["paths_by_length"], {str(n): 8**n for n in range(1, 5)})
        by_length = self.archive["strata"]["length"]
        by_flags = self.archive["strata"]["authorization"]
        for n in range(1, 5):
            row = by_length[str(n)]
            self.assertEqual(row["n"], 8**n)
            self.assertEqual(row["bad"]["v06"], 8 if n == 4 else 0)
            self.assertEqual(row["allowed"], n * 8**n // 2)
            self.assertEqual(row["ff"], (n - 1) * 8**n // 4)
            groups = [by_flags["".join(p)] for p in product("FD", repeat=n)]
            self.assertTrue(all(g["n"] == 4**n for g in groups))
            for code in self.faults:
                self.assertEqual(row["bad"][code], sum(g["bad"][code] for g in groups))

    def test_original_counts_and_profile_weighting(self):
        prior = asset("permutations.json")
        for budget, row in self.archive["budgets"].items():
            original = prior["budgets"][budget]
            self.assertEqual(
                row["paired_plans_and_verdicts_sha256"], original["paired_plans_and_verdicts_sha256"]
            )
            for arm in ("scheduler", "random"):
                self.assertEqual(Fraction(row[arm]["mean_found"]) * 64, original[arm]["found_total"])
                for code, count in original[arm]["found_by_version"].items():
                    self.assertEqual(Fraction(row[arm]["by_version"][code]) * 64, count)
            for field in ("mean_allowed", "mean_ff"):
                self.assertEqual(row["scheduler"][field], row["authorization"][field])
            samples = {"length": [], "authorization": []}
            for profile in row["profiles"]:
                draws = profile["draws"]
                self.assertEqual((draws["F"], draws["D"]), (4, 4))
                self.assertEqual(sum(len(k) * v for k, v in draws.items()), int(budget))
                for arm, counts in (("authorization", draws), ("length", study.lengths(draws))):
                    expected = study.expected(self.archive["strata"][arm], counts)
                    samples[arm].extend([expected] * profile["orders"])
            for arm, rows in samples.items():
                self.assertEqual(len(rows), 64)
                self.assertEqual(study.means(rows, self.faults), row[arm])


if __name__ == "__main__":
    unittest.main()
