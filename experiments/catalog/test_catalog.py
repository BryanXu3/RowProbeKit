"""Check import isolation, the selected order and the masking regression."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from experiments.catalog import catalog, replay


class CatalogTests(unittest.TestCase):
    def test_fixture_uses_only_the_standard_library(self):
        root = Path(catalog.__file__).resolve().parent
        code = (
            "import catalog, sys\n"
            'assert catalog.MANIFEST["cases"][0]["tool"] == "order_contact"\n'
            'assert "rowprobekit" not in sys.modules\n'
        )
        subprocess.run(
            [sys.executable, "-B", "-S", "-c", code],
            cwd=root,
            env={**os.environ, "PYTHONPATH": ""},
            check=True,
            timeout=10,
        )

    def test_masking_and_declared_type_distinction(self):
        actual = replay.study()
        self.assertEqual(actual, json.loads(replay.SNAPSHOT.read_bytes()))
        for key, masked, plain in (("masked", 9, 0), ("plain", 0, 9)):
            view = actual[key]
            self.assertEqual(
                view["view_columns"], ["order_id", "region", "phone", "state", "case_status", "service"]
            )
            self.assertEqual(view["action_width"], 6)
            self.assertEqual((view["catalog_type"], view["sqlite_typeof"]), ("TEXT", "text"))
            self.assertEqual(view["valid_rows"], 9)
            self.assertEqual(view["mask_matches"], masked)
            self.assertEqual(view["plain_matches"], plain)
        self.assertIsNone(actual["masked"]["sqlite_declaration"])
        self.assertEqual(actual["plain"]["sqlite_declaration"], "TEXT")
        self.assertEqual(actual["comparison"]["transition"], "regression")
        self.assertEqual(
            actual["comparison"]["findings"],
            [
                {"probe": "base", "code": "VALUE_MISMATCH"},
                {"probe": "prefix", "code": "INVARIANT_CHANGED"},
                {"probe": "suffix", "code": "VALUE_MISMATCH"},
            ],
        )

    def test_each_change_affects_only_the_selected_customer_and_segment(self):
        def source(probe):
            with catalog._world(probe, False) as db:
                self.assertEqual(db.execute("PRAGMA database_list").fetchall(), [(0, "main", "")])
                self.assertEqual(db.execute("SELECT COUNT(*) FROM orders").fetchone(), (12,))
                self.assertEqual(db.execute("PRAGMA query_only").fetchone(), (1,))
                return dict(
                    db.execute("SELECT o.order_id,c.phone FROM orders o JOIN customer c USING(customer_id)")
                )

        original = source("base")
        args = {"order_id": 103}
        for probe in ("prefix", "suffix", "base"):
            with self.subTest(probe=probe):
                current = source(probe)
                differences = {order for order in original if original[order] != current[order]}
                self.assertEqual(differences, set() if probe == "base" else {103})
                before, observed = original[103], current[103]
                self.assertEqual(len(before), len(observed))
                self.assertEqual(before[:-4] != observed[:-4], probe == "prefix")
                self.assertEqual(before[-4:] != observed[-4:], probe == "suffix")
                for raw in (False, True):
                    result = catalog.lookup(probe, args, raw=raw)
                    expected = observed if raw else "****" + observed[-4:]
                    self.assertTrue(result == {"phone": expected})
                    self.assertTrue(expected not in replay.SNAPSHOT.read_text(encoding="utf-8"))

    def test_fixed_inputs_only(self):
        args = {"order_id": 103}
        for probe, request, raw in (
            ("other", args, False),
            ("base", {"order_id": 104}, False),
            ("base", {"order_id": 103.0}, False),
            ("base", args | {"raw": True}, False),
            ("prefix", args, "false"),
        ):
            with self.assertRaises(ValueError):
                catalog.lookup(probe, request, raw=raw)


if __name__ == "__main__":
    unittest.main()
