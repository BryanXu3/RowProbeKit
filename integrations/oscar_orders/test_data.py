"""Invoice and sampling regressions. No external workbook, reader or Django needed."""

import hashlib
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from integrations.oscar_orders import audit, extract
from integrations.oscar_orders.business import Sample


def line(invoice, *, buyer="10001", day="1", quantity="1", price="1.00"):
    return invoice, quantity, day, price, buyer


class InvoiceTests(unittest.TestCase):
    def test_duplicate_lines_roundoff_and_latest_interval(self):
        item = line("200001", day="2", quantity="3", price="1.25")
        intervals = {}
        sales, stats = extract.aggregate(
            [
                item,
                line("200002", day="3.5000000001", price="0.0100000001"),
                item,
                line("200003", day="1", price="9.00"),
            ],
            intervals=intervals,
        )
        self.assertEqual(sales, {"10001": [1, 750, 900]})
        self.assertEqual(intervals, {"10001": 2160})
        self.assertEqual((stats["lines"], stats["accepted_invoices"]), (4, 3))

    def test_one_bad_line_removes_the_whole_invoice(self):
        for reason, bad in (
            ("buyer", {"buyer": ""}),
            ("buyer", {"buyer": "10002"}),
            ("buyer", {"buyer": "0000"}),
            ("time", {"day": "2"}),
            ("time", {"day": "1.00001"}),
            ("quantity", {"quantity": "0"}),
            ("quantity", {"quantity": "-2"}),
            ("quantity", {"quantity": "1.5"}),
            ("price", {"price": "0"}),
            ("price", {"price": "-0.01"}),
            ("price", {"price": "1.001"}),
        ):
            with self.subTest(reason=reason, bad=bad):
                sales, stats = extract.aggregate(
                    [line("200001"), line("200002", day="3"), line("200001", **bad)]
                )
                self.assertEqual(sales, {})
                self.assertEqual(stats["removed_" + reason], 1)
                self.assertEqual((stats["accepted_invoices"], stats["single_invoice"]), (1, 1))

    def test_exclusions_count_only_the_first_reason(self):
        _, stats = extract.aggregate(
            [
                line("C200001", buyer="", quantity="-1"),
                line("１２３４５６"),
                line("12345"),
                line("200004", buyer="", day="", quantity="0"),
                line("200005", day="", quantity="0"),
                line("200006", quantity="0", price="0"),
            ]
        )
        self.assertEqual(stats["lines_without_buyer"], 2)
        self.assertEqual(stats["invoices"], 6)
        self.assertEqual(
            {k: v for k, v in stats.items() if k.startswith("removed_")},
            {"removed_non_sale": 3, "removed_buyer": 1, "removed_time": 1, "removed_quantity": 1},
        )

    def test_even_an_older_tie_disqualifies_the_buyer(self):
        intervals = {}
        sales, stats = extract.aggregate(
            [line(str(200000 + i), day=d) for i, d in enumerate(("1", "1", "2", "3"))],
            intervals=intervals,
        )
        self.assertEqual((sales, intervals), ({}, {}))
        self.assertEqual((stats["tied_time"], stats["accepted_invoices"]), (1, 4))


class SelectionTests(unittest.TestCase):
    def setUp(self):
        # First repeated bucket finishes last. One price has three buyers,
        # another repeats across the regular split, and one falls past the cap.
        prices = (170, 255, 170, 220, 330, 440, 220, 330, 440, 220, 170, 880)
        buyers = [str(10000 + i) for i in range(len(prices))]
        buyers.sort(key=lambda b: hashlib.sha256(("oscar-order-v1/" + b).encode()).digest())
        self.sales = {buyers[i]: [prices[i], 300 + i] for i in reversed(range(len(buyers)))}
        self.sample = extract.sample(self.sales, {"eligible_buyers": len(buyers)}, pairs=1, limit=3)

    def test_hash_order_cap_global_aliases_and_wraparound(self):
        self.assertEqual(
            self.sample["cohorts"],
            {
                "regular": [["b0001", "b0002"]],
                "matched": [["b0003", "b0008"], ["b0004", "b0006"], ["b0005", "b0007"]],
                "rotated": [["b0003", "b0006"], ["b0004", "b0007"], ["b0005", "b0008"]],
            },
        )
        counts = audit.check_selection(self.sales, self.sample, regular_pairs=1, limit=3)
        self.assertEqual((counts["eligible_pairs"], counts["eligible_equal_latest_pairs"]), (66, 8))
        self.assertEqual(
            (counts["outside_regular_pairs"], counts["outside_regular_equal_latest_pairs"]), (45, 6)
        )
        stats = self.sample["stats"]
        self.assertEqual(
            (stats["tied_latest_values_outside_regular"], stats["buyers_in_those_ties"]), (4, 9)
        )
        self.assertEqual((stats["sample_buyers"], stats["sample_orders"]), (8, 16))
        self.assertTrue(all(type(value) is int for value in counts.values()))

    def test_no_control_for_a_single_pair_and_too_few_customers(self):
        _, _, groups = extract.select(self.sales, {}, pairs=1, limit=1)
        self.assertEqual(len(groups["matched"]), 1)
        self.assertEqual(groups["rotated"], [])
        with self.assertRaises(ValueError):
            extract.select(self.sales, {}, pairs=7)

    def test_reject_reordered_pairs_wrong_history_and_count_drift(self):
        for key in ("regular", "matched", "rotated", "history", "counts"):
            with self.subTest(key=key):
                changed = deepcopy(self.sample)
                if key == "history":
                    changed["orders"][0]["pence"] += 1
                elif key == "counts":
                    changed["stats"]["buyers_in_those_ties"] -= 1
                else:
                    changed["cohorts"][key][0].reverse()
                with self.assertRaises(audit.AuditError):
                    audit.check_selection(self.sales, changed, regular_pairs=1, limit=3)

    def test_wrong_zip_rejected_before_optional_reader(self):
        with self.assertRaisesRegex(audit.AuditError, "original UCI 352 ZIP"):
            audit.audit(Path(__file__))

    def test_cli_does_not_echo_reader_exceptions(self):
        with (
            patch("sys.argv", ["audit", "private-path"]),
            patch.object(audit, "audit", side_effect=ValueError("private-cell")),
            self.assertRaises(SystemExit) as error,
        ):
            audit.main()
        self.assertNotIn("private", str(error.exception))

    def test_frozen_sample_accounting_and_control_membership(self):
        sample = Sample()
        stats = sample.stats
        self.assertEqual(
            (stats["lines"], stats["invoices"], stats["accepted_invoices"]), (541909, 25900, 18468)
        )
        self.assertEqual((stats["eligible_buyers"], stats["eligible_invoices"]), (2757, 15059))
        self.assertEqual((len(sample.bills), len(sample.rows)), (176, 926))
        self.assertEqual(
            {k: len(v) for k, v in sample.cohorts.items()}, {"regular": 64, "matched": 24, "rotated": 24}
        )
        occupied = {buyer for pair in sample.cohorts["regular"] for buyer in pair}
        tied = {buyer for pair in sample.cohorts["matched"] for buyer in pair}
        controls = {buyer for pair in sample.cohorts["rotated"] for buyer in pair}
        self.assertEqual(tied, controls)
        self.assertTrue(occupied.isdisjoint(tied))
        self.assertEqual(occupied | tied, set(sample.bills))
        for group, pairs in sample.cohorts.items():
            equal = sum(sample.bills[a][0]["pence"] == sample.bills[b][0]["pence"] for a, b in pairs)
            self.assertEqual(equal, 24 if group == "matched" else 0)


if __name__ == "__main__":
    unittest.main()
