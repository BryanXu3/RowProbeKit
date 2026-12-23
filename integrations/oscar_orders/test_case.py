"""Exercise the single-case CLI and public files without importing Django."""

import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from xml.etree import ElementTree

import rowprobekit as kit
from integrations.oscar_orders import case


class LookupDouble:
    def __init__(self):
        self.bills = case.Sample().bills
        self.lookups = self.selects = 0

    def lookup(self, buyer, rank):
        self.lookups += 1
        self.selects += 1
        row = self.bills[buyer][rank - 1]
        return row["order"], row["pence"]


class CaseTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.shop = LookupDouble()
        self.open = self.enterContext(patch.object(case.Sample, "open", return_value=self.shop))

    def invoke(self, *args, expected):
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                status = case.main(list(map(str, args)))
            except SystemExit as exc:
                status = exc.code
        self.assertEqual(status, expected)
        if expected == 2:
            self.assertEqual(stdout.getvalue(), "")
            self.assertTrue(stderr.getvalue())
            return stderr.getvalue()
        self.assertEqual(stderr.getvalue(), "")
        return stdout.getvalue()

    def receipt(self, folder):
        self.assertEqual(
            {p.name for p in folder.iterdir()}, {"index.html", "summary.md", "junit.xml", "history.json"}
        )
        receipt = kit.load(folder / "history.json")
        kit.validate_history(receipt)
        xml = ElementTree.parse(folder / "junit.xml").getroot()
        self.assertEqual(int(xml.attrib["tests"]), len(receipt["paths"]))
        return receipt

    def test_customer_switch_adds_a_known_witness_without_replacing_any_old_steps(self):
        args = ("--code", "v13", "--strategy", "pinned", "--lang", "en")
        self.assertIn("Candidate 58 calls", self.invoke(*args, expected=0))
        path = ("--require-path", "A2F", "B1F")
        message = self.invoke(*args, *path, *path, expected=1)
        self.assertIn("Candidate 62 calls", message)
        self.assertIn("A2F → B1F", message)

    def test_invalid_required_paths_stop_before_opening_a_shop(self):
        for path in (("A1F",), ("A1F", "other"), ("B1F",) * 9):
            self.invoke("--require-path", *path, expected=2)
        self.open.assert_not_called()

    def test_default_uses_one_capture_per_build_and_saves_redacted_failure(self):
        with patch.object(case, "capture", wraps=case.capture) as capture:
            text = self.invoke("--out", self.root, expected=1)
        self.assertEqual([call.args[1] for call in capture.call_args_list], ["reference", "v10"])
        self.assertEqual(self.shop.selects, 32 + 28)
        self.assertIn("只看回复 PASS", text)
        self.assertIn("核对回复和来源 FAIL", text)
        self.assertIn("B1F → A1F → B1F", text)
        self.assertIn("调用 44 次，执行 28 次 SELECT", text)
        result = self.receipt(self.root)
        self.assertFalse(result["outputs_only"])
        self.assertEqual(result["verdict"], "fail")
        public = text + "".join(p.read_text(encoding="utf-8") for p in self.root.iterdir())
        for field in ('"runs"', '"pence"', '"request"', '"results"', '"sources"'):
            self.assertNotIn(field, public)
        for bills in case.Sample().pair("matched", 1):
            for row in bills:
                for key in ("buyer", "order", "pence"):
                    self.assertNotIn(str(row[key]), public)

    def test_outputs_only_uses_reply_receipt_and_exit_code(self):
        out = self.root / "new"
        text = self.invoke("--outputs-only", "--lang", "en", "--out", out, expected=0)
        self.assertIn("Replies and origins FAIL", text)
        self.assertIn("Final verdict PASS · Replies only", text)
        result = self.receipt(out)
        self.assertTrue(result["outputs_only"])
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(kit.history_findings(result), [])

    def test_review_and_clean_control(self):
        text = self.invoke("--code", "v09", expected=3)
        self.assertIn("缺少来源证据", text)
        self.assertIn("最终判定 REVIEW", text)
        text = self.invoke("--code", "v12", expected=0)
        self.assertNotIn("异常路径", text)
        self.assertIn("最终判定 PASS", text)

    def test_focused_keeps_only_two_cold_checks_and_one_sequence(self):
        for code, status, selects in (("v01", 1, 6), ("v12", 0, 8)):
            out = self.root / code
            text = self.invoke("--strategy", "focused", "--code", code, "--out", out, expected=status)
            self.assertIn(f"候选版调用 8 次，执行 {selects} 次 SELECT", text)
            result = self.receipt(out)
            self.assertEqual([p["path"] for p in result["paths"]], [["A1F"], ["B1F"], ["A1F", "B1F"]])

    def test_alternate_plans_and_groups(self):
        for strategy, status, calls, selects in (
            ("manual", 0, 44, 24),
            ("reset", 0, 44, 32),
            ("22", 1, 44, 24),
            ("44", 1, 88, 42),
            ("88", 1, 176, 80),
        ):
            with self.subTest(strategy=strategy):
                text = self.invoke("--strategy", strategy, "--lang", "en", expected=status)
                self.assertIn(f"Candidate {calls} calls, {selects} SELECTs", text)
        for group in ("regular", "rotated"):
            text = self.invoke("--group", group, "--pair", "2", expected=1)
            self.assertIn("只看回复 FAIL", text)

    def test_both_checks_are_required_even_if_only_one_is_saved(self):
        for mode, flag in (("full", ["--outputs-only"]), ("reply", [])):
            expected = {"full": "fail", "reply": "pass"}
            expected[mode] = "review"
            with patch.object(
                case, "handcheck", side_effect=[({"full": "pass", "reply": "pass"}, {}), (expected, {})]
            ):
                self.invoke(*flag, "--out", self.root, expected=2)
            self.assertFalse(any(self.root.iterdir()))

    def test_unverified_reference_stops_before_the_candidate(self):
        with (
            patch.object(case, "handcheck", return_value=({"full": "review", "reply": "pass"}, {})),
            patch.object(case, "capture", wraps=case.capture) as capture,
        ):
            self.invoke("--out", self.root, expected=2)
        self.assertEqual(capture.call_count, 1)
        self.assertFalse(any(self.root.iterdir()))

    def test_bad_arguments_and_destinations_stop_before_opening_oscar(self):
        for flag, value in (
            ("--pair", "0"),
            ("--pair", "25"),
            ("--pair", "bad"),
            ("--group", "other"),
            ("--code", "reference"),
            ("--strategy", "21"),
            ("--lang", "bad"),
            ("--g", "regular"),
        ):
            self.invoke(flag, value, expected=2)
        protected = self.root / "summary.md"
        protected.write_text("keep", encoding="utf-8")
        empty = self.root / "empty"
        empty.mkdir()
        alias = self.root / "alias"
        alias.symlink_to(empty, target_is_directory=True)
        for path in (protected, self.root, alias):
            self.invoke("--out", path, expected=2)
        empty.rmdir()
        self.invoke("--out", alias, expected=2)
        self.assertEqual(protected.read_text(encoding="utf-8"), "keep")
        self.open.assert_not_called()

    def test_recheck_directory_after_oscars_startup(self):
        protected = self.root / "notes.txt"

        def open_shop():
            protected.write_text("keep", encoding="utf-8")
            return self.shop

        self.open.side_effect = open_shop
        self.invoke("--out", self.root, expected=2)
        self.assertEqual(list(self.root.iterdir()), [protected])
        self.assertEqual(protected.read_text(encoding="utf-8"), "keep")

    def test_private_exception_messages_are_never_printed(self):
        for error in (ModuleNotFoundError, OSError, RuntimeError, ValueError):
            self.open.side_effect = error("PRIVATE")
            message = self.invoke("--lang", "en", expected=2)
            self.assertNotIn("PRIVATE", message)
            if error is ModuleNotFoundError:
                self.assertIn("integrations/oscar_orders/requirements.txt", message)


if __name__ == "__main__":
    unittest.main()
