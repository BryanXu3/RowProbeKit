"""Cross-check combinatorial counts and representative full SQLite reports."""

import json
import unittest
from collections import Counter
from math import comb

from experiments.omissions import study


class OmissionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.run_data = study.study()
        cls.saved = json.loads((study.ROOT / "results.json").read_bytes())

    def test_fast_run_covers_all_key_sets_but_does_not_claim_adapter_runs(self):
        fixtures = list(study.fixtures())
        self.assertEqual(len(set(fixtures)), 128)
        self.assertEqual(Counter(len(f) for f in fixtures), {k + 1: comb(7, k) for k in range(8)})
        self.assertTrue(all(f[0] == 0 for f in fixtures))
        self.assertEqual(self.run_data["fixtures_by_neighbor_count"], {"0": 26, "1": 48, "2": 42, "3": 12})
        self.assertNotIn("rowprobekit_two_passes", self.run_data)
        self.assertEqual(
            self.run_data, {k: v for k, v in self.saved.items() if k != "rowprobekit_two_passes"}
        )

    def test_totals_follow_from_free_choices_of_rows(self):
        # At size d, 2**d - 1 keys can compete. For constant-only omissions,
        # only 2**(3-d) - 1 non-target keys can be present.
        normal = sum(comb(3, d) * (128 - 2 ** (8 - 2**d)) for d in (1, 2, 3))
        constant = sum(comb(3, d) * 2 ** (2 ** (3 - d) - 1) for d in (1, 2, 3))
        cells = self.run_data["sqlite_two_passes"]
        self.assertEqual(cells, self.run_data["expected"])
        self.assertEqual(len(cells), 4)
        for name, c in cells.items():
            front = name == "first_target_front"
            self.assertEqual((c["omissions"], c["controls"], c["false_alarms"]), (896, 128, 0))
            self.assertEqual((c["with_neighbor"], c["negative"]), (714, 660))
            self.assertEqual((c["normal"], c["constant_only"]), (0 if front else normal, constant))
            self.assertEqual(c["combined"], 660 if front else 896 - constant)
            self.assertEqual(c["combined"], c["normal"] + c["added"])
            self.assertEqual(c["undetected"], 896 - c["combined"])

    def test_archived_adapter_summary_excludes_the_singleton(self):
        for name, raw in self.run_data["expected"].items():
            summary = self.saved["rowprobekit_two_passes"][name]
            adjusted = dict(raw)
            adjusted["controls"] -= 1
            for field in ("omissions", "undetected", "constant_only"):
                adjusted[field] -= 7
            self.assertEqual({k: summary[k] for k in adjusted}, adjusted)
            self.assertEqual(summary["default_reports"], 127 * 8)
            self.assertEqual(summary["expanded_reports"], 102 * 8)
            self.assertEqual(summary["no_neighbor_input_errors"], 25 * 8)

    def test_retained_column_can_supply_a_negative_witness(self):
        # Drop a. The existing key 100 rules out changing a, but changing b
        # to request absent 010 fetches 110 even if 000 is first.
        keys = (0, 4, 6)
        negatives = study.neighbors(keys)
        self.assertEqual(negatives, {"absent-02": 2})
        self.assertEqual(study.predict(keys, 4, "first", negatives), {0: (0,), 2: (6,)})
        self.assertEqual(study.predict(keys, 4, "filter", negatives), {0: (0, 4), 2: (6,)})

    def test_adapter_on_controls_hidden_omissions_and_distinct_request_outcomes(self):
        for keys, omit, method, hits in (
            ((0, 3), 0, "filter", (False, False)),
            ((0, 3), 1, "filter", (False, True)),
            ((0, 3), 1, "first", (False, True)),
            ((0, 3), 4, "filter", (False, False)),
            ((0, 4), 4, "first", (False, False)),
            ((4, 0), 4, "first", (True, False)),
            ((4, 0), 4, "filter", (True, False)),
            ((0, 4, 6), 4, "filter", (True, True)),
        ):
            with self.subTest(keys=keys, omit=omit, method=method):
                negatives = study.neighbors(keys)
                expected = study.predict(keys, omit, method, negatives)
                counts = Counter()
                self.assertEqual(study.verify_kit(keys, omit, method, negatives, expected, counts), hits)
                self.assertEqual(counts["expanded_reports"], int(bool(negatives)))
                self.assertEqual(counts["no_neighbor_input_errors"], int(not negatives))

    def test_wrong_identity_fails_even_if_business_result_and_count_match(self):
        keys = (0, 3)
        negatives = study.neighbors(keys)
        wrong = {0: (0,), 1: (3,), 2: (3,)}
        with self.assertRaisesRegex(AssertionError, "absent-03"):
            study.verify_kit(keys, 1, "filter", negatives, wrong, Counter())


if __name__ == "__main__":
    unittest.main()
