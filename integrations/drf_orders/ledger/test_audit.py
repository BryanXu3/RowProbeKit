"""Portable checks on recorded evidence, contracts, sample overlap and cost."""

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from integrations.drf_orders.ledger import audit


class LedgerAuditTests(unittest.TestCase):
    def test_independent_counts_and_subsets(self):
        policies = audit.checked()["policies"]
        cells = [r for events in policies.values() for signals in events.values() for r in signals.values()]
        self.assertEqual((len(cells), sum(r["requests"] for r in cells)), (112, 27748))
        nested = [r["equal_prices"] for r in cells if "equal_prices" in r]
        self.assertEqual(len(nested), 14)
        self.assertTrue(all(r["requests"] == 4 and not r["reply_fail"] for r in nested))
        for row in [*cells, *nested]:
            self.assertEqual(row["outside"] + row["stale"] + row["version_diff"], row["full_fail"])
            self.assertEqual(row["id_fail"], row["record_fail"])
            self.assertEqual(row["hidden_fail"], row["reply_fail"])
            for extra in ("id", "hidden"):
                self.assertEqual(row[extra + "_fail"] + row[extra + "_review"], row["hits"])

    def test_version_is_a_separate_obligation(self):
        policies = audit.checked()["policies"]
        restored = policies["row"]["restore"]["advanced"]
        self.assertEqual((restored["reply_fail"], restored["record_fail"]), (0, 0))
        self.assertEqual((restored["version_diff"], restored["id_review"]), (176, 176))
        self.assertEqual(policies["both"]["narrow"]["held"]["outside"], 176)
        self.assertEqual(policies["both"]["append"]["advanced"]["stale"], 0)
        self.assertEqual(policies["ledger"]["narrow"]["advanced"]["outside"], 176)
        self.assertEqual(policies["grant"]["append"]["advanced"]["stale"], 750)
        self.assertEqual(policies["cutoff"]["cancel"]["held"]["hidden_review"], 2)
        self.assertEqual(policies["cutoff"]["empty"]["held"]["hidden_fail"], 176)

    def test_revalidation_is_a_query_even_on_a_hit(self):
        policies = audit.checked()["policies"]
        for key, meta, amount in (("both", 176, 176), ("version", 176, 0), ("direct", 0, 176)):
            row = policies[key]["backfill"]["advanced"]
            self.assertEqual((row["meta_selects"], row["amount_selects"]), (meta, amount))
            self.assertEqual(row["full_fail"], 0)

    def test_untrusted_snapshot(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.json"
            for field, value in (("hits", True), ("extra", 0), ("full_fail", False), ("example", {})):
                data = audit.checked()
                data["policies"]["both"]["append"]["advanced"]["equal_prices"][field] = value
                path.write_text(json.dumps(data), encoding="utf-8")
                with self.subTest(field=field), self.assertRaises(ValueError):
                    audit.checked(path)
            path.write_text('{"price":1,"price":2}', encoding="utf-8")
            with self.assertRaises(ValueError):
                audit.checked(path)

    def test_timing_batches_and_recomputed_medians(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "timing.json"
            for field, value in (
                ("batch_ns", [True] * 6),
                ("batch_ns", [10] * 5),
                ("median_per_get_ns", 1),
            ):
                data = audit.checked_timing()
                data["cases"]["backfill"][field]["both"] = value
                path.write_text(json.dumps(data), encoding="utf-8")
                with self.subTest(field=field), self.assertRaises(ValueError):
                    audit.checked_timing(path)


if __name__ == "__main__":
    unittest.main()
