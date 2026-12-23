"""Exercise the starter in a clean directory using both advertised entry points."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from importlib.resources import files
from pathlib import Path

import rowprobekit

STARTER = files("rowprobekit").joinpath("templates", "starter.py.txt").read_text(encoding="utf-8")
GOOD = "CANDIDATE = by_tracking_id"
BROKEN = "CANDIDATE = by_depot"


class StarterTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.script = self.root / "test_lookup.py"
        self.assertEqual(STARTER.count(GOOD), 1)

    def check_run(self, args, expected):
        # The inherited PYTHONPATH may be relative to the repository.
        package_root = Path(rowprobekit.__file__).resolve().parent.parent
        result = subprocess.run(
            [sys.executable, *args],
            cwd=self.root,
            env={**os.environ, "PYTHONPATH": str(package_root), "PYTHONDONTWRITEBYTECODE": "1"},
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
            timeout=20,
        )
        self.assertEqual(result.returncode, expected, result.stdout)
        self.assertIn("Ran 1 test", result.stdout)
        return result.stdout

    def test_run_break_and_repair(self):
        for args in (["test_lookup.py"], ["-m", "unittest", "discover"]):
            with self.subTest(args=args):
                self.script.write_text(STARTER, encoding="utf-8")
                self.check_run(args, 0)
                self.script.write_text(STARTER.replace(GOOD, BROKEN), encoding="utf-8")
                failure = self.check_run(args, 1)
                self.assertIn("INVARIANT_CHANGED", failure)
                self.assertIn("RESPONSIVE_STUCK", failure)
                self.script.write_text(STARTER, encoding="utf-8")
                self.check_run(args, 0)
                self.assertEqual(list(self.root.iterdir()), [self.script])

    def test_uncommenting_save_report_exports_a_failed_check(self):
        line = '# rowprobekit.save_report(report, "lookup-report")'
        self.assertEqual(STARTER.count(line), 1)
        self.script.write_text(STARTER.replace(GOOD, BROKEN).replace(line, line[2:]), encoding="utf-8")
        self.check_run(["test_lookup.py"], 1)
        output = self.root / "lookup-report"
        self.assertEqual({f.name for f in output.iterdir()}, {"index.html", "report.json", "junit.xml"})
        report = json.loads((output / "report.json").read_bytes())
        self.assertEqual(report["verdict"], "fail")
        self.assertEqual(report["cases"][0]["transition"], "regression")
