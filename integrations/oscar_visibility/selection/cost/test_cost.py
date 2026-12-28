"""Smoke tests for work equivalence and aggregation. No speed threshold."""

import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from integrations.oscar_visibility.selection.cost import repeat, run


class CostTests(unittest.TestCase):
    def test_order_is_balanced_for_each_mode_and_subrun(self):
        orderings = list(run.schedule(1))
        for mode in run.MODES:
            selected = [order for name, order, _ in orderings if name == mode]
            self.assertEqual(len(set(selected)), 24)
            for first in (True, False):
                subset = [order for name, order, flag in orderings if name == mode and flag == first]
                self.assertEqual(len(subset), 12)
                for index in range(4):
                    self.assertEqual(
                        Counter(order[index] for order in subset), dict.fromkeys(run.METHODS, 3)
                    )

    def test_subtract_inside_each_matched_block(self):
        # Marginal medians differ by +9 us. The paired median is -9 us.
        samples = [
            {"plain": {"bare": {"gate": a * 1000}, "single": {"gate": b * 1000}}}
            for a, b in ((10, 20), (11, 2), (100, 21))
        ]
        self.assertEqual(
            run.differences(samples, "single", "bare"),
            {"median_us": -9, "min_us": -79, "max_us": 10, "positive": 1},
        )

    def test_saved_measurement_and_damaged_blocks(self):
        import json

        raw = repeat.OUTPUT.read_bytes()
        saved = json.loads(raw)
        repeat.verify(saved)
        for mutate in (
            lambda d: d["nanoseconds"].pop(),
            lambda d: d["nanoseconds"][0]["normal"].pop(),
            lambda d: d["nanoseconds"][0]["wrong_display"][0].__setitem__(0, True),
            lambda d: d["summary"]["normal"]["paired_delta_us"].__setitem__("single_minus_bare", 10),
            lambda d: d["settings"]["selects"]["declared"].__setitem__("probe", 0),
        ):
            damaged = json.loads(raw)
            mutate(damaged)
            with self.assertRaises(ValueError):
                repeat.verify(damaged)

    def test_real_queries_and_restored_instrumentation(self):
        single = run.load()
        with single.open_store() as shop:
            from django.template.base import Template

            def functions():
                return (
                    single.first_page,
                    single.check_visibility,
                    single.paired.check_visibility,
                    single.paired.mark_display,
                    single.card.render,
                    Template.render,
                )

            before = functions()
            budgets = run.counts_for(single, shop)
            self.assertEqual(functions(), before)
            self.assertFalse(shop.reader.execute_wrappers)
            self.assertTrue(shop.reader.get_autocommit() and shop.writer.get_autocommit())
        self.assertEqual(
            budgets,
            {
                "bare": {"first": 2, "writer": 1, "lookup": 2, "probe": 0},
                "declared": {"first": 2, "writer": 1, "lookup": 2, "probe": 1},
                "single": {"first": 2, "writer": 1, "lookup": 2, "probe": 1},
                "paired": {"first": 4, "writer": 2, "lookup": 4, "probe": 2},
            },
        )


if __name__ == "__main__":
    unittest.main()
