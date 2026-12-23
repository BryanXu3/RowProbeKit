"""Check the fixed quantity lists and both replay paths without a workbook or third-party packages."""

import json
import unittest
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from integrations.oscar_orders.business import Sample
from integrations.oscar_page import units


class QuantityTests(unittest.TestCase):
    def test_frozen_aliases_and_accounting(self):
        sample = Sample()
        orders = units.units()
        self.assertEqual((len(sample.bills), len(orders)), (176, 926))
        self.assertEqual(set(orders), {row["order"] for row in sample.rows})
        self.assertEqual(sum(map(len, orders.values())), 17236)
        self.assertEqual(sum(map(sum, orders.values())), 216916)
        self.assertEqual(sum(len(q) > len(set(q)) for q in orders.values()), 770)
        self.assertEqual(
            json.loads(units.FILE.read_bytes()), {"counts": units._counts(orders), "orders": orders}
        )
        orders["o00001"].clear()
        self.assertEqual(units.units()["o00001"], [20])

    def test_bytes_checked_even_if_json_would_match(self):
        raw = units.FILE.read_bytes()
        with (
            patch.object(Path, "read_bytes", return_value=raw + b" "),
            self.assertRaisesRegex(ValueError, "Frozen"),
        ):
            units.units()

    def test_schema_aliases_and_counts(self):
        sample = SimpleNamespace(rows=[{"order": "o00001"}])
        orders = {"o00001": [1, 2]}
        counts = {"orders": 1, "lines": 2, "units": 3}
        valid = {"orders": orders, "counts": counts}
        self.assertEqual(units._validate(valid, sample), orders)
        for bad in (
            {**valid, "buyer": "extra"},
            {**valid, "orders": {"o00002": [1, 2]}},
            *(
                {**valid, "counts": {**counts, key: value}}
                for key, value in (("orders", True), ("lines", 3), ("units", 4))
            ),
            *({**valid, "orders": {"o00001": q}} for q in ([], [2, 1], [0, 3], [True, 2], [1.0, 2])),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                units._validate(bad, sample)

    def test_reject_wrong_zip_and_hide_source_values(self):
        with self.assertRaisesRegex(ValueError, "original UCI"):
            units.check(Path(__file__))
        with (
            patch("sys.argv", ["units", "private-path", "--check"]),
            patch.object(units, "check", side_effect=ValueError("private-cell")),
            self.assertRaises(SystemExit) as error,
        ):
            units.main()
        self.assertNotIn("private", str(error.exception))


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.sample = SimpleNamespace(
            bills={
                "b0001": [
                    {"order": "o00001", "minute": 2, "pence": 1000},
                    {"order": "o00002", "minute": 1, "pence": 1000},
                ]
            }
        )
        self.expected = {"o00001": [2, 3, 3], "o00002": [4]}
        # The older sale comes first in the source. The latest two identical lines
        # are separated by a different sale that is invalidated by its last row.
        self.lines = [
            ("200002", "4", "1", "2.50", "10001"),
            ("200001", "3", "2", "1.00", "10001"),
            ("200003", "1", "2", "10.00", "10001"),
            ("200001", "2", "2.0000000001", "2.00", "10001"),
            ("200001", "3", "2", "1.00", "10001"),
            ("200003", "1", "2", "0", "10001"),
            ("C200001", "5", "2", "2.00", "10001"),
        ]

    def test_xml_time_order_roundoff_duplicates_and_bad_invoice(self):
        invoices = defaultdict(list)
        self.assertEqual(list(units._capture(self.lines, invoices)), self.lines)
        self.assertEqual(units._assign(invoices, ["10001"], self.sample), self.expected)
        invoices["200002"][0] = ("10001", 1440, 4, 251)
        with self.assertRaisesRegex(ValueError, "Invoice differs"):
            units._assign(invoices, ["10001"], self.sample)
        invoices["200002"][0] = ("10001", 2880, 4, 250)
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            units._assign(invoices, ["10001"], self.sample)

    def test_independent_time_join_and_amount_check(self):
        targets = {("10001", 1): ("o00002", 1000), ("10001", 2): ("o00001", 1000)}
        rows = [
            (200002, None, None, 4, 1, 2.50, 10001, None),
            (200001, None, None, 3, 2, 1, 10001, None),
            (200003, None, None, 1, 2, 10, 10001, None),
            (200001, None, None, 2, 2, 2, 10001, None),
            (200001, None, None, 3, 2, 1, 10001, None),
            (200003, None, None, 1, 2, 0, 10001, None),
            ("C200001", None, None, 5, 2, 2, 10001, None),
        ]
        self.assertEqual(units._replay(rows, targets), self.expected)
        with self.assertRaisesRegex(ValueError, "More than one sale"):
            units._replay(rows[:-2], targets)
        with self.assertRaisesRegex(ValueError, "Missing"):
            units._replay(rows[1:], targets)
        targets["10001", 2] = ("o00001", 999)
        with self.assertRaisesRegex(ValueError, "total differs"):
            units._replay(rows, targets)


if __name__ == "__main__":
    unittest.main()
