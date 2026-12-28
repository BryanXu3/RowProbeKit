"""Run with python3.11 -ISB. These checks never configure an application or a database."""

import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from integrations.oscar_page.amounts import verify


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.synthetic = json.loads((verify.HERE / "results.json").read_bytes())
        self.aggregate = json.loads((verify.HERE / "aggregate.json").read_bytes())

    def test_valid_and_unmodified(self):
        original = deepcopy((self.synthetic, self.aggregate))
        self.assertIsNone(verify.validate(self.synthetic, self.aggregate))
        self.assertEqual((self.synthetic, self.aggregate), original)

    def test_synthetic_ambiguity_wrong_sources_and_repeated_conditions(self):
        for index, field, replacement in (
            (0, "page", True),
            (1, "source_slots", list(range(1, 21))),
            (2, "mode", "exchange"),
            (3, "verdict", "pass"),
            (4, "issues", {"wrong_source": 1}),
            (6, "counts", {"unknown": 1}),
        ):
            doc = deepcopy(self.synthetic)
            doc["rows"][index][field] = replacement
            with self.assertRaises(ValueError):
                verify.validate(doc, self.aggregate)

    def test_denominators_selection_query_peaks_and_extra_payloads(self):
        for path, value in (
            (("sample", "within_page_pairs", "equal"), 6),
            (("arms", "native", "expected_rows"), 925),
            (("arms", "native", "sql", "max_delta"), False),
            (("arms", "equal_swap", "pages"), 7),
            (("arms", "different_swap", "sql", "requests_each"), 180),
            (("arms", "equal_swap", "confirmed_swapped_cells"), 11),
            (("arms", "native", "payload"), "private value"),
        ):
            doc = deepcopy(self.aggregate)
            node = doc
            for key in path[:-1]:
                node = node[key]
            node[path[-1]] = value
            with self.assertRaises(ValueError) as exc:
                verify.validate(self.synthetic, doc)
            self.assertNotIn("private value", str(exc.exception))


if __name__ == "__main__":
    unittest.main()
