"""Exercise the standalone arithmetic check, paired consumer and offline export."""

import io
import json
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from integrations.odoo_sales import audit, native, run, score, writer  # noqa: E402

HERE = Path(__file__).resolve().parent


class SalesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archive = audit.read(HERE / "observations.json")
        cls.results = audit.checked()

    def test_library_reproduces_independent_result(self):
        audit.same(score.score(self.archive["runs"]), self.results, "all")

    def test_replay_writers_for_every_read(self):
        for observation in self.archive["runs"]:
            pages = observation["baseline"][:]
            for edit in observation["edits"]:
                pages.extend((edit["changed"], edit["restored"]))
            for page in pages:
                if page["orders"]:
                    got = writer.project(page["orders"], page["lines"])
                    audit.same(got, page["writers"], "projected")
                    reversed_lines = list(reversed(page["lines"]))
                    audit.same(writer.project(page["orders"], reversed_lines), got, "reordered detail")

    def test_detached_object_is_missing_evidence(self):
        row = {"id": "Q02-3", "cents": 1000}
        self.assertEqual(writer.emit([row], [row.copy()], True)["sources"], [None])
        self.assertEqual(writer.emit([row], [row], True)["sources"], ["Q02-3"])
        self.assertEqual(writer.emit([row, row], [row], True)["sources"], [None])
        self.assertIsNone(writer.emit([row], [row], False)["sources"])

    def test_price_alone_is_not_an_identity(self):
        expected = self.results["cases"]
        for method in ("swap", "mix"):
            self.assertEqual(expected[method]["totals"]["amount_fail"], 0)
            self.assertEqual(expected[method]["totals"]["kept"]["fail"], 6)
            self.assertEqual(expected[method]["totals"]["scalar"]["review"], 11)
        self.assertEqual(expected["sum"]["totals"]["scalar"]["review"], 11)
        self.assertEqual(expected["unequal"]["totals"]["scalar"], {"pass": 0, "fail": 6, "review": 5})

    def test_line_choice_changes_coverage(self):
        mixed = self.results["cases"]["mix"]
        self.assertEqual(mixed["totals"]["edit_fail"], {"1": 0, "3": 6})
        self.assertEqual(mixed["rows"]["Q01"]["edits"]["1"], {"own": 4201, "peer": 4200, "verdict": "pass"})
        self.assertEqual(mixed["rows"]["Q01"]["edits"]["3"], {"own": 4200, "peer": 4201, "verdict": "fail"})
        self.assertNotIn("edits", mixed["rows"]["Q03"])

    def test_invalid_scope(self):
        for slots in ([["Q01"], ["Q01X"]], [["Q01"], ["Q01", "Q01"]], [["Q01"], []]):
            with self.assertRaises(ValueError):
                score.assert_scope(slots, ["Q01"])

    def test_hidden_source_does_not_mask_a_known_error(self):
        runs = deepcopy(self.archive["runs"])
        for trial in runs:
            trial["baseline"][0]["writers"]["mix"]["Q01"]["kept"]["sources"][0] = None
        self.assertEqual(score.cells(runs, "mix", 0, "Q01")["kept"], "fail")
        for trial in runs:
            trial["baseline"][0]["writers"]["mix"]["Q01"]["kept"]["sources"][2] = None
        self.assertEqual(score.cells(runs, "mix", 0, "Q01")["kept"], "review")

    def test_repeated_observations_must_agree(self):
        runs = deepcopy(self.archive["runs"])
        runs[0]["baseline"][0]["writers"]["sum"]["Q01"]["scalar"]["cents"] += 1
        with self.assertRaises(ValueError):
            score.cells(runs, "sum", 0, "Q01")

    def test_corrupted_native_observation_rejected(self):
        for path, value in (
            (("calls", "sale.order.search_read"), 27),
            (("baseline", 3, "orders"), [{"id": "Q01X"}]),
            (("baseline", 1, "lines", 0, "unit"), True),
            (("baseline", 0, "lines", 0, "id"), "Q01-3"),
            (("baseline", 2, "orders", 1, "cents"), 3015.0),
            (("edits", 0, "edit"), "Q02-1"),
            (("edits", 1, "changed", "orders", 0, "cents"), 4200),
            (("edits", 0, "restored", "lines", 2, "subtotal"), 999),
            (("baseline", 0, "writers", "mix", "Q01", "kept", "sources", 2), "Q01-3"),
            (("baseline", 2, "writers", "sum", "Q10", "scalar", "sources"), ["Q10-1"]),
        ):
            with self.subTest(path=path):
                archive = deepcopy(self.archive)
                obj = archive["runs"][0]
                for part in path[:-1]:
                    obj = obj[part]
                obj[path[-1]] = value
                with self.assertRaises(ValueError):
                    audit.check_data(archive, self.results)

    def test_corrupted_browser_or_summary_rejected(self):
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / "new"
            run.save(output, self.archive, self.results)
            with self.assertRaises(FileExistsError):
                run.save(output, self.archive, self.results)
            with (output / "evidence.js").open("a", encoding="utf-8") as stream:
                stream.write(" ")
            with self.assertRaises(ValueError):
                audit.checked(output)
        results = deepcopy(self.results)
        results["cases"]["mix"]["totals"]["edit_fail"]["1"] = 6
        with self.assertRaises(ValueError):
            audit.check_data(self.archive, results)

    def test_forwards_and_reverse_are_distinct(self):
        forward, reverse = self.archive["runs"]
        self.assertNotEqual(forward["baseline"][0]["lines"], reverse["baseline"][0]["lines"])
        self.assertEqual(forward["baseline"][0]["writers"], reverse["baseline"][0]["writers"])
        with self.assertRaises(ValueError):
            score.score([forward, forward])

    def test_exports(self):
        for method, mode, code in (("sum", "kept", 0), ("mix", "kept", 1), ("mix", "scalar", 3)):
            receipt = audit.receipt(self.results, method, mode, "Q01", "3")
            self.assertEqual(receipt["sources"] is None, mode == "scalar")
            with patch.object(sys, "argv", ["audit", "--case", method, mode, "Q01", "3"]):
                with redirect_stdout(io.StringIO()) as stream:
                    self.assertEqual(audit.main(), code)
                self.assertEqual(json.loads(stream.getvalue()), receipt)
            with TemporaryDirectory() as tmp:
                path = Path(tmp) / "receipt.json"
                path.write_text(json.dumps(receipt), encoding="ascii")
                command = [sys.executable, "-ISB", HERE / "audit.py", "--verify", path]
                response = subprocess.run(command, capture_output=True, check=False)
                self.assertEqual(response.returncode, code)
                self.assertEqual(json.loads(response.stdout), receipt)
                receipt["actual"] += 1
                path.write_text(json.dumps(receipt), encoding="ascii")
                self.assertEqual(subprocess.run(command, capture_output=True, check=False).returncode, 2)
        self.assertIsNone(audit.receipt(self.results, "mix", "kept", "Q03", "1")["edit"])
        with self.assertRaises(ValueError):
            audit.receipt(self.results, "native", "scalar", "Q01", "3")

    def test_malformed_export_refused(self):
        for data in ('{"case":"sum","case":"swap"}', '{"case":"hidden"}', "null"):
            with TemporaryDirectory() as tmp:
                path = Path(tmp) / "receipt.json"
                path.write_text(data, encoding="ascii")
                result = subprocess.run(
                    [sys.executable, "-ISB", HERE / "audit.py", "--verify", path],
                    capture_output=True,
                    check=False,
                )
                self.assertEqual(result.returncode, 2)

    def test_no_rounding_or_boolean_price(self):
        self.assertEqual(native.cents(30.15), 3015)
        for invalid in (True, "42", 1.0001, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                native.cents(invalid)


if __name__ == "__main__":
    unittest.main()
