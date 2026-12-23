"""Archived figures must agree with their constituents before appearing in the browser."""

import unittest
from unittest.mock import patch

from integrations.oscar_orders.business import Sample, asset
from scripts import shop_pages


class CostTables(unittest.TestCase):
    def test_checked_in_timing_and_call_tables(self):
        self.assertEqual(shop_pages._cost()["batch"]["iterations"], 12)
        self.assertEqual(shop_pages._scored(Sample())["matched"]["primary"]["cost"]["selects"], 9888)

    def test_batch_extrema_and_single_report_median_are_derived(self):
        for table in ("summary_ms", "single_comparison"):
            with self.subTest(table=table):
                source = asset("crossover.json")
                if table == "summary_ms":
                    source[table]["manual"]["max"] = -1
                else:
                    source[table]["compare_ms"]["median"] = 99999
                with self.assertRaises(ValueError):
                    shop_pages._verify_batch(source, 12, {"manual", "library", "paired"})

    def test_reduced_batch_and_changed_statement_count_are_rejected(self):
        for key in ("length", "selects", "save_ms"):
            with self.subTest(key=key):
                source = asset("benchmark.json")
                if key == "length":
                    source["comparison_samples"].pop()
                else:
                    source["comparison_samples"][1][key] = -1
                with self.assertRaises(ValueError):
                    shop_pages._verify_batch(source, 10, {"manual", "library"})

    def test_candidate_and_reference_read_totals_are_cross_checked(self):
        for key in ("candidate", "reference"):
            for name, method in (
                ("results.json", "manual"),
                ("plans.json", "44"),
                ("regression.json", "pinned"),
            ):
                with self.subTest(key=key, name=name):
                    source = asset(name)
                    source["groups"]["regular"][method][key]["selects"] += 1
                    with patch.object(
                        shop_pages,
                        "asset",
                        side_effect=lambda k, source=source, name=name: source if k == name else asset(k),
                    ):
                        with self.assertRaises(ValueError):
                            shop_pages._scored(Sample())

    def test_control_counts_opportunities_and_expectations(self):
        source = asset("permutations.json")
        self.assertEqual(shop_pages._conditional(source)["44"]["scheduler"]["mean_found"], "6.000000")
        for key in ("receipt", "frequency", "exposure", "draws", "mean", "expectation"):
            data = asset("conditional.json")
            row = data["budgets"]["44"]
            if key == "receipt":
                row["paired_plans_and_verdicts_sha256"] = "0" * 64
            elif key == "frequency":
                row["scheduler"]["by_version"]["v05"] = "1.000000"
            elif key == "exposure":
                row["scheduler"]["mean_ff"] = "0.000000"
            elif key == "draws":
                row["profiles"][0]["draws"]["F"] += 1
            elif key == "mean":
                row["random"]["mean_found"] = "9.000000"
            else:
                row["authorization"]["mean_found"] = "0.000000"
            with (
                self.subTest(key=key),
                patch.object(
                    shop_pages,
                    "asset",
                    side_effect=lambda k, data=data: data if k == "conditional.json" else asset(k),
                ),
            ):
                with self.assertRaises(ValueError):
                    shop_pages._conditional(source)

    def test_mandatory_order_kept_even_when_call_count_matches(self):
        data = asset("regression.json")
        data["groups"]["matched"]["pinned"]["paths"][-1].reverse()
        with patch.object(
            shop_pages, "asset", side_effect=lambda k: data if k == "regression.json" else asset(k)
        ):
            with self.assertRaisesRegex(ValueError, "Regression schedule"):
                shop_pages._scored(Sample())
