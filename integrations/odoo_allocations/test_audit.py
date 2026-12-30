"""Cross-check the frozen controls, native traces, library and downloadable receipts."""

import json
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from integrations.odoo_allocations import audit, consumer, run  # noqa: E402
from integrations.odoo_allocations.design import HERE  # noqa: E402


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reads = audit.read(HERE / "observations.json")
        cls.results = audit.checked()

    def test_library_reproduces_all_predictions(self):
        audit.same(consumer.score(self.reads["runs"]), self.results, "library")
        for price in audit.PRICES:
            cases = self.results["prices"][price]["cases"]
            self.assertEqual(len(cases["split"]["outputs"]), 6)
            self.assertEqual(len(cases["merge"]["outputs"]), 2)
            self.assertEqual(cases["split"]["report"], cases["merge"]["report"])
            self.assertEqual(cases["late"]["before"], cases["merge"])
            self.assertEqual({k: v for k, v in cases["late"].items() if k != "before"}, cases["swap"])

    def test_rounding_hides_the_first_edit(self):
        for price, total, lost in (
            ("1250", "pass", "review"),
            ("1251", "pass", "review"),
            ("1252", "fail", "fail"),
        ):
            cases = self.results["prices"][price]["cases"]
            self.assertEqual(
                cases["swap"]["checks"], {"centers": total, "membership": "pass", "sources": "pass"}
            )
            self.assertEqual(cases["swap"]["report"]["pairs"].count("different"), 4)
            self.assertEqual(cases["missing"]["report"]["verdict"], lost)
            self.assertEqual(cases["missing"]["report"]["pairs"], ["unknown"] * 4 + ["match"] * 2)
            self.assertEqual(cases["round"]["report"]["pairs"], ["match"] * 5 + ["different"])

    def test_reordering_and_detachment(self):
        lines = self.reads["runs"][0]["baseline"]["lines"]
        for case in audit.CASES:
            self.assertEqual(consumer.export(lines, case), consumer.export(list(reversed(lines)), case))
        first = consumer.write(lines, "missing")
        self.assertEqual([p["source"] for p in first[0]["parts"]], [None, None, "C"])
        self.assertEqual([p["source"] for p in consumer.write(lines, "swap")[0]["parts"]], ["A", "B", "C"])

    def test_bad_direction_missing_or_inconsistent_prices_abort_scoring(self):
        for path, value in (
            (("direction",), "reverse"),
            (("baseline", "lines", 0, "total"), 1102),
            (("edits", 0, "changed", "lines", 2, "unit"), 1250),
            (("edits", 0, "changed", "lines", 1, "source"), "A"),
            (("edits", 0, "changed", "lines", 0, "total"), 1102),
            (("edits", 1, "restored", "lines", 1, "unit"), 1),
        ):
            with self.subTest(path=path), self.assertRaises(ValueError):
                runs = deepcopy(self.reads["runs"])
                entry = runs[0]
                for part in path[:-1]:
                    entry = entry[part]
                entry[path[-1]] = value
                consumer.score(runs)

    def test_altered_native_record_fails_independent_audit(self):
        for path, value in (
            (("calls", "authenticate"), True),
            (("baseline", "tax"), 500.0),
            (("baseline", "lines", 2, "discount"), 0),
            (("edits", 0, "changed", "lines", 1, "quantity"), 3),
            (("edits", 1, "restored", "lines", 2, "net"), 2001),
            (("edits", 0, "delta"), 2),
        ):
            with self.subTest(path=path), self.assertRaises(ValueError):
                changed = deepcopy(self.reads)
                entry = changed["runs"][0]
                for part in path[:-1]:
                    entry = entry[part]
                entry[path[-1]] = value
                audit.check_data(changed, self.results)

    def test_unexpected_client_or_decision_fails_audit(self):
        for path, value in (
            (("swap", "checks", "membership"), "fail"),
            (("swap", "outputs", 1, "parts", 0, "amount"), 880),
            (("late", "before", "report", "verdict"), "fail"),
            (("missing", "outputs", 0, "parts", 0, "source"), "A"),
            (("round", "report", "pairs", 5), "match"),
        ):
            with self.subTest(path=path), self.assertRaises(ValueError):
                result = deepcopy(self.results)
                entry = result["prices"]["1250"]["cases"]
                for part in path[:-1]:
                    entry = entry[part]
                entry[path[-1]] = value
                audit.check_data(self.reads, result)

    def test_browser_copy_and_non_overwrite(self):
        with TemporaryDirectory() as temp:
            dest = Path(temp) / "new"
            run.save(dest, self.reads, self.results)
            with self.assertRaises(FileExistsError):
                run.save(dest, self.reads, self.results)
            with (dest / "evidence.js").open("a", encoding="utf-8") as stream:
                stream.write(" ")
            with self.assertRaises(ValueError):
                audit.checked(dest)

    def test_public_receipts_and_exit_codes(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "allocation-example.json"

            def call(*args):
                return subprocess.run(
                    [sys.executable, "-ISB", HERE / "audit.py", *args], check=False, capture_output=True
                )

            for case, price, code in (
                ("split", "1250", 0),
                ("swap", "1251", 1),
                ("missing", "1250", 3),
                ("missing", "1252", 1),
                ("late", "1252", 1),
            ):
                response = call("--case", case, price)
                self.assertEqual(response.returncode, code)
                expected = deepcopy(audit.receipt(self.results, case, price))
                self.assertEqual(json.loads(response.stdout), expected)
                path.write_bytes(response.stdout)
                self.assertEqual(call("--verify", path).returncode, code)
                expected["report"]["verdict"] = "changed"
                path.write_text(json.dumps(expected), encoding="utf-8")
                self.assertEqual(call("--verify", path).returncode, 2)
            for raw in (
                '{"case":"swap","case":"late"}',
                "[]",
                "null",
                '{"case":"swap","price":1250}',
                "x" * 1048577,
            ):
                path.write_text(raw, encoding="utf-8")
                self.assertEqual(call("--verify", path).returncode, 2)


if __name__ == "__main__":
    unittest.main()
