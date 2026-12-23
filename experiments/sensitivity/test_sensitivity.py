"""Verify the study against both published results and independent expectations."""

import json
import unittest
from pathlib import Path

from study import EDITS, fixtures, measure, study


class SensitivityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = study()
        cls.cells = {(r["order"], r["edit"]): r for r in cls.data["conditions"]}

    def test_published_result_and_fixed_denominator(self):
        expected = Path(__file__).with_name("results.json")
        self.assertEqual(self.data, json.loads(expected.read_bytes()))
        self.assertEqual((self.data["pairs"], self.data["defective_sql_pairs"]), (16, 12))
        self.assertEqual(len(self.cells), 13)
        for cell in self.cells.values():
            self.assertEqual(cell["wrong_base"] + cell["never_wrong"], 16)
            self.assertEqual(cell["wrong_probe_only"], 0)
            self.assertEqual(cell["false_alarms_any_method"], 0)

    def test_reference_and_weighting(self):
        row = self.cells["AB", "B.status"]
        self.assertEqual(row["wrong_base"], 12)
        self.assertEqual(row["detected"], {"snapshot": 4, "output": 8, "source": 12})
        self.assertEqual(row["equal_sql_recall"], {"snapshot": "1/4", "output": "1/2", "source": "1"})

    def test_no_active_error_has_no_recall(self):
        for edit in EDITS:
            row = self.cells["CBA", edit]
            self.assertEqual(row["wrong_base"], 0)
            self.assertIsNone(row["equal_sql_recall"])

    def test_same_value_blind_spot_and_intervention(self):
        for order, signals in (("CAB", [8, 0, 0, 0]), ("ABC", [0, 8, 0, 0])):
            rows = [self.cells[order, edit] for edit in EDITS]
            self.assertEqual([row["other_changed"] for row in rows], signals)
            self.assertTrue(all(row["detected"]["output"] == 8 for row in rows))
            self.assertTrue(all(row["detected"]["source"] == 12 for row in rows))
        self.assertEqual(self.cells["CAB", "B.status"]["other_changed_same_value"], 4)
        self.assertEqual(self.cells["ABC", "C.status"]["wrong_same_value"], 12)
        self.assertEqual(self.cells["ABC", "C.status"]["detected"]["snapshot"], 0)

    def test_reused_distractor_is_a_different_customer(self):
        items, successor = fixtures()
        for item in items.values():
            a, b, c = (item["rows"][role] for role in "ABC")
            self.assertEqual(a["status"], c["status"])
            self.assertEqual(len({a["user_id"], b["user_id"], c["user_id"], item["alternate"]}), 4)
        rows = measure(items, successor, "ABC", "C.status")
        collisions = [row for row in rows if row["kind"] == "collision"]
        self.assertEqual(len(collisions), 4)
        self.assertTrue(all(row["wrong"] and not row["output"] and row["source"] for row in collisions))


if __name__ == "__main__":
    unittest.main()
