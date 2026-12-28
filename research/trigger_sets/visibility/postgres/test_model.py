"""Offline falsification checks for the PostgreSQL and SQLite observation pair."""

import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3]))

from research.trigger_sets.visibility.postgres.model import verify  # noqa: E402


class ComparisonTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.postgres = json.loads((HERE / "results.json").read_bytes())
        cls.sqlite = json.loads((HERE.parent / "results.json").read_bytes())

    def test_matched_lookups(self):
        rows = verify(self.postgres, self.sqlite)
        self.assertEqual([r["observations"] for r in rows], [18, 18, 18])
        self.assertEqual([r["stale"] for r in rows], [4, 8, 8])
        self.assertEqual([r["missed_by_amount"] for r in rows], [2, 4, 4])
        self.assertEqual([r["reader_behind"] for r in rows], [0, 6, 6])
        self.assertEqual([r["reuse_possible"] for r in rows], [4, 2, 2])

    def test_lost_or_duplicated_conditions(self):
        for i in range(len(self.postgres["rows"])):
            with self.subTest(i=i), self.assertRaises(ValueError):
                copy = deepcopy(self.postgres)
                copy["rows"][i] = copy["rows"][i - 1]
                verify(copy, self.sqlite)

    def test_reject_a_plausible_verdict_with_inconsistent_evidence(self):
        for field, value in [
            ("orders", [1, 2]),
            ("selects", [1, 1]),
            ("same_object", 1),
            ("reader", 1),
            ("reply", "different"),
            ("gate", "pass"),
            ("finding", "reader_behind"),
        ]:
            copy = deepcopy(self.postgres)
            self.assertNotEqual(json.dumps(value), json.dumps(copy["rows"][0][field]))
            copy["rows"][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify(copy, self.sqlite)

    def test_reader_probe_matters_when_the_amount_and_order_do_not_change(self):
        # Both engines reuse order 1, but the read-committed probe can see order 2.
        self.assertEqual(self.postgres["rows"][0]["orders"], self.sqlite["rows"][0]["orders"])
        self.assertNotEqual(self.postgres["rows"][0]["reader"], self.sqlite["rows"][0]["reader"])
        copy = deepcopy(self.sqlite)
        copy["rows"][0]["reader"] = 2
        with self.assertRaises(ValueError):
            verify(self.postgres, copy)

    def test_controls_and_private_fields(self):
        copy = deepcopy(self.postgres)
        copy["controls"][0]["first_read_after_commit"] = 1
        with self.assertRaises(ValueError):
            verify(copy, self.sqlite)
        copy = deepcopy(self.postgres)
        copy["query_text"] = "unexpected"
        with self.assertRaises(ValueError):
            verify(copy, self.sqlite)


if __name__ == "__main__":
    unittest.main()
