"""Check every archived metric independently, with a standard-library interpreter."""

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from integrations.drf_orders.latest import audit


class PortableTests(unittest.TestCase):
    def test_denominators(self):
        data = audit.checked()
        self.assertEqual(
            [data[k] for k in ("orders", "buyers", "matched_buyers", "rotation")], [926, 176, 49, 13]
        )
        rows = [m for cases in data["policies"].values() for m in cases.values()]
        self.assertEqual(len(rows), 20)
        self.assertEqual(sum(r["requests"] for r in rows), 2528)
        self.assertEqual(sum(r["warmups"] for r in rows), 1824)
        for row in rows:
            self.assertEqual(row["requests"], row["hits"] + row["misses"] + row["skipped"])
            self.assertEqual(row["requests"], row["status_200"] + row["status_403"])

    def test_both_controls_required(self):
        rows = audit.checked()["policies"]
        self.assertEqual(rows["scoped"]["revoked"]["status_200"], 176)
        self.assertEqual(rows["guarded"]["equal"]["wrong_origin"], 52)
        self.assertEqual(rows["fixed"]["repeat"]["hits"], 176)
        self.assertEqual(rows["shared"]["cold"]["selects"], 176)
        self.assertEqual(rows["fixed"]["cold"]["selects"], 0)
        self.assertEqual(rows["shared"]["equal"]["hidden_review"], 52)
        self.assertEqual(rows["shared"]["different"]["hidden_fail"], 52)

    def test_wrong_totals_extra_fields_and_types(self):
        with TemporaryDirectory() as directory:
            file = Path(directory) / "snapshot.json"
            for key, value in (
                ("selects", False),
                ("wrong_origin", 51),
                ("hits", 53),
                ("hidden_review", 0),
                ("buyer", "sensitive"),
                ("warmups", 1),
            ):
                data = audit.checked()
                data["policies"]["shared"]["equal"][key] = value
                file.write_text(json.dumps(data), encoding="utf-8")
                with self.subTest(key=key), self.assertRaises(ValueError):
                    audit.checked(file)
            file.write_text('{"other":0,"other":1}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Repeated"):
                audit.checked(file)


if __name__ == "__main__":
    unittest.main()
