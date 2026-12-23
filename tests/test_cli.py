"""Exercise the installed module interface from outside the source checkout."""

import json
import os
import stat
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from xml.etree import ElementTree

import rowprobekit
from rowprobekit import InputError, capture, compare, denied, ok, save_report
from rowprobekit.cli import main
from rowprobekit.output import documents
from rowprobekit.showcase import runs

PACKAGE_ROOT = Path(rowprobekit.__file__).resolve().parent.parent


class CLITests(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory(prefix="rpk-test-")))
        self.demo = self.home / "demo with spaces"
        self.target = self.home / "report"
        self.execute(0, "demo", "--out", self.demo)

    def execute(self, expected, *args):
        output, error = StringIO(), StringIO()
        with redirect_stdout(output), redirect_stderr(error):
            code = main([str(a) for a in args])
        self.assertEqual(code, expected, error.getvalue())
        if code == 2:
            self.assertEqual(output.getvalue(), "")
            self.assertIn("rowprobekit:", error.getvalue())
            return error.getvalue()
        self.assertEqual(error.getvalue(), "")
        return output.getvalue()

    def check(self, expected, after="v2.json", *args):
        return self.execute(
            expected, "check", self.demo / "contract.json", self.demo / "v1.json", self.demo / after, *args
        )

    def test_cli_from_unrelated_directory(self):
        process = subprocess.run(
            [sys.executable, "-B", "-m", "rowprobekit", "--version"],
            cwd=self.home,
            env={**os.environ, "PYTHONPATH": str(PACKAGE_ROOT)},
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertIn(rowprobekit.__version__, process.stdout)

    def test_actual_exit_codes_and_junit(self):
        for status, filename, output, xml in [
            (1, "v2.json", "report.json", "junit.xml"),
            (0, "v2-fixed.json", "fixed.json", "fixed.xml"),
        ]:
            value = self.check(status, filename, "--json", "--out", self.target)
            self.assertEqual(json.loads(value), json.loads((self.demo / output).read_text()))
            self.assertEqual(json.loads(value), json.loads((self.target / "report.json").read_text()))
            self.assertEqual((self.target / "junit.xml").read_bytes(), (self.demo / xml).read_bytes())
            self.assertEqual(
                {p.name for p in self.target.iterdir()}, {"report.json", "index.html", "junit.xml"}
            )
            root = ElementTree.parse(self.target / "junit.xml").getroot()
            self.assertEqual(root.get("tests"), "7")
            self.assertEqual(len(root.findall(".//failure")), 5 * status)
            self.assertEqual(len(root.findall(".//error")), status)
            if os.name == "posix":
                for p in self.target.iterdir():
                    self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o600)
        self.assertIn("eligible: 15/21", self.check(1))
        self.assertIn("INVARIANT_CHANGED", self.check(1))

    def test_review_does_not_exit_success(self):
        modified = json.loads((self.demo / "v2-fixed.json").read_bytes())
        modified["events"].pop()
        (self.demo / "partial.json").write_text(json.dumps(modified))
        output = self.check(3, "partial.json", "--out", self.target)
        self.assertIn("MISSING_CALL", output)
        xml = ElementTree.parse(self.target / "junit.xml").getroot()
        self.assertEqual((xml.get("failures"), xml.get("errors")), ("0", "1"))
        self.assertEqual(xml.find(".//error").get("type"), "inconclusive")
        self.assertIn("unresolved", output)

    def test_invalid_never_prints_observation_or_erases_input(self):
        canary = "DO_NOT_COPY_THIS_PAYLOAD"
        (self.demo / "x.json").write_text('{"extra":"' + canary + '"}')
        self.assertNotIn(canary, self.check(2, "x.json", "--json", "--out", self.target))
        self.assertFalse(self.target.exists())
        path = self.demo / "report.json"
        before = path.read_bytes()
        self.assertIn("overwrite", self.check(2, "report.json", "--out", self.demo))
        self.assertEqual(before, path.read_bytes())
        self.check(2, "missing.json")
        self.check(2, "v1.json")

    def test_protects_existing_files_and_links(self):
        self.execute(2, "demo", "--out", self.demo)
        self.execute(2, "init", "--out", self.demo)
        self.execute(0, "init", "--out", self.target)
        self.assertEqual([p.name for p in self.target.iterdir()], ["test_lookup.py"])
        self.execute(2, "init", "--out", self.target)
        sentinel = self.target / "report.json"
        sentinel.write_text("original")
        if os.name != "posix":
            return
        (self.target / "junit.xml").symlink_to(sentinel)
        self.check(2, "v2.json", "--out", self.target)
        self.assertEqual(sentinel.read_text(), "original")
        self.assertFalse((self.target / "index.html").exists())
        (self.home / "shortcut").symlink_to(self.demo, target_is_directory=True)
        self.check(2, "v2.json", "--out", self.home / "shortcut")

    def test_does_not_overwrite_an_unrelated_page_or_an_edited_report(self):
        self.target.mkdir()
        page = self.target / "index.html"
        page.write_text("my project")
        self.assertIn("new output directory", self.check(2, "v2.json", "--out", self.target))
        self.assertEqual(page.read_text(), "my project")
        self.assertEqual(list(self.target.iterdir()), [page])
        demo_before = {p: p.read_bytes() for p in self.demo.iterdir()}
        self.check(2, "v2.json", "--out", self.demo)
        self.assertEqual(demo_before, {p: p.read_bytes() for p in self.demo.iterdir()})
        page.unlink()
        self.check(1, "v2.json", "--out", self.target)
        page.write_text("my notes")
        before = {p: p.read_bytes() for p in self.target.iterdir()}
        self.check(2, "v2-fixed.json", "--out", self.target)
        self.assertEqual(before, {p: p.read_bytes() for p in self.target.iterdir()})

    def test_recovers_from_interrupted_publication(self):
        replace = os.replace

        def interrupted(src, dest):
            if Path(src).name == "index.html":
                raise PermissionError("interrupted")
            replace(src, dest)

        for strategy in ("new", "refresh"):
            if strategy == "refresh":
                self.check(1, "v2.json", "--out", self.target)
            before = {p: p.read_bytes() for p in self.target.glob("*")}
            with patch("rowprobekit.output.os.replace", side_effect=interrupted):
                self.check(2, "v2-fixed.json", "--out", self.target)
            self.assertEqual(before, {p: p.read_bytes() for p in self.target.glob("*")})


class ReportTests(TestCase):
    def test_reporting_respects_observation_boundaries(self):
        marker = "PRIVATE_DATA_&</script>_NOT_FOR_REPORT"
        case = {
            "id": "redacted",
            "tool": "profile",
            "args": {"id": marker},
            "expect": {"result": marker},
            "sources": ["SYNTHETIC_ROW_SECRET"],
            "probes": [
                {"id": "outside", "kind": "invariant"},
                {"id": "inside", "kind": "responsive", "expect": {"result": marker + "-new"}},
                {"id": "unauthorized", "kind": "deny"},
            ],
        }
        spec = {"format": "rowprobekit/v1", "name": "redaction", "cases": [case]}

        def read(_case, probe, *_):
            if probe == "unauthorized":
                return denied()
            return ok({"result": marker + ("-new" if probe == "inside" else "")}, ["SYNTHETIC_ROW_SECRET"])

        def drop(*_):
            return denied()

        reports = compare(spec, capture(spec, "left", read), capture(spec, "right", drop))
        self.assertEqual(reports["verdict"], "fail")
        self.assertEqual(
            reports["summary"]["evidence"]["after"],
            {
                "eligible": {"match": 0, "mismatch": 3, "unknown": 0},
                "denials": {"match": 1, "mismatch": 0, "unknown": 0},
                "rows": {"match": 0, "mismatch": 0, "unknown": 3},
            },
        )
        with TemporaryDirectory() as directory:
            path = save_report(reports, directory)
            self.assertEqual(path, Path(directory) / "index.html")
            for p in path.parent.iterdir():
                data = p.read_text(encoding="utf-8")
                self.assertNotIn("PRIVATE_DATA_", data)
                self.assertNotIn("SYNTHETIC_ROW_SECRET", data)

    def test_tampered_summary_not_exported(self):
        spec, captures = runs()
        for key, wrong in [
            ("candidate_calls", 0),
            ("evidence", {"raw": "bad"}),
            ("expected_calls_per_build", 2),
        ]:
            report = compare(spec, *captures[:2])
            report["summary"][key] = wrong
            with self.assertRaises(InputError):
                documents(report)

    def test_conflicting_local_details_are_rejected_before_writing(self):
        spec, captures = runs()
        for key, value in (
            ("findings", []),
            ("incomplete", True),
            ("gate", "pass"),
            ("calls", 1),
            ("kind", "deny"),
            ("source", "different"),
            ("relation", "changed"),
            ("output_delta", "changed"),
            ("verdict", "review"),
        ):
            with self.subTest(field=key):
                report = compare(spec, *captures[:2])
                case = report["cases"][0]
                if key in {"findings", "incomplete"}:
                    case["after"][key] = value
                elif key == "gate":
                    case[key] = value
                elif key == "output_delta":
                    case[key]["base"] = value
                else:
                    case["after"]["worlds"][0][key] = value
                with self.assertRaises(InputError):
                    documents(report)

    def test_demo_is_deterministic(self):
        first = runs()
        self.assertEqual(first, runs())
        report = compare(first[0], *first[1][:2])
        self.assertEqual(report["summary"]["candidate"], {"pass": 1, "review": 1, "fail": 5})
        after = report["summary"]["evidence"]["after"]
        self.assertEqual([after[k]["match"] for k in ("eligible", "denials", "rows")], [15, 6, 6])
        self.assertEqual(after["rows"]["unknown"], 3)
        self.assertEqual(after["rows"]["mismatch"], 3)
