"""Portable count reconstruction and corruption checks."""

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from integrations.drf_orders.windows import audit


class WindowAuditTests(unittest.TestCase):
    def test_population_and_invariants(self):
        data = audit.checked()
        cells = [c for key in data["policies"].values() for change in key.values() for c in change.values()]
        self.assertEqual(len(cells), 18)
        self.assertEqual(sum(r["requests"] for r in cells), 10056)
        strata = [r["equal_prices"] for r in cells if "equal_prices" in r]
        self.assertEqual(len(strata), 12)
        self.assertTrue(all(r["requests"] == 4 and r["reply_fail"] == 0 for r in strata))
        for r in [*cells, *strata]:
            self.assertEqual(r["requests"], r["hits"] + r["selects"])
            self.assertEqual(r["outside"] + r["stale"], r["combined_fail"])
            self.assertEqual(r["hidden_fail"], r["reply_fail"])

    def test_noop_and_missed_revision(self):
        rows = audit.checked()["policies"]
        self.assertEqual(rows["revision"]["repeat"]["bumped"]["selects"], 176)
        self.assertEqual(rows["cutoff"]["repeat"]["bumped"]["selects"], 0)
        self.assertEqual(rows["revision"]["expand"]["held"]["stale"], 750)
        self.assertEqual(rows["revision"]["narrow"]["held"]["outside"], 750)
        self.assertEqual(rows["buyer"]["expand"]["bumped"]["hidden_review"], 4)
        self.assertEqual(rows["cutoff"]["narrow"]["held"]["outside"], 0)

    def test_reject_corruption_and_extra_fields(self):
        with TemporaryDirectory() as folder:
            target = Path(folder) / "counts.json"
            for name, value in (("selects", False), ("stale", 750), ("hidden_review", 0), ("raw", "id")):
                snapshot = audit.checked()
                snapshot["policies"]["buyer"]["narrow"]["held"][name] = value
                target.write_text(json.dumps(snapshot), encoding="utf-8")
                with self.subTest(name=name), self.assertRaises(ValueError):
                    audit.checked(target)
            target.write_text('{"a":1,"a":1}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Repeated"):
                audit.checked(target)


if __name__ == "__main__":
    unittest.main()
