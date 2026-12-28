"""Test the checkout, or copy this test beside django_selection.py to check an installed wheel."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory


class SelectionExampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = Path(__file__).resolve().with_name("django_selection.py")
        cls.cmd = [sys.executable, "-IB"]
        if not source.is_file():
            root = Path(__file__).resolve().parents[4]
            source = root / "examples/django_selection.py"
            cls.cmd += [
                "-c",
                "import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); "
                "runpy.run_path(sys.argv.pop(1),run_name='__main__')",
                str(root / "src"),
            ]
        cls.folder = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.script = copyfile(source, cls.folder / source.name)

    def launch(self, *args):
        process = subprocess.run(
            [*self.cmd, str(self.script), *args],
            cwd=self.folder,
            check=False,
            env={**os.environ, "TMPDIR": str(self.folder)},
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(list(self.folder.iterdir()), [self.script])
        self.assertNotRegex(process.stdout + process.stderr, r"4200|SELECT|sqlite|orders|private|Traceback")
        return process

    def test_exit_status_evidence_and_cost(self):
        for mode, status, finding, declared, selected, rows, probes in (
            ("normal", 0, "current", "pass", "pass", 2, 1),
            ("wrong-display", 1, "wrong_selection", "pass", "fail", 2, 1),
            ("wrong-claim", 1, "wrong_claim", "fail", "pass", 2, 1),
            ("hidden", 3, "selection_unknown", "pass", "review", 2, 1),
            ("missing-rows", 3, "fetch_unknown", "review", "review", None, None),
            ("broken", 2, "lookup_error", "error", "error", None, None),
        ):
            with self.subTest(mode=mode):
                proc = self.launch(mode)
                self.assertEqual(proc.stderr, "")
                result = json.loads(proc.stdout)
                self.assertEqual((proc.returncode, result["finding"]), (status, finding))
                self.assertEqual(result["verdict"], ("pass", "fail", "error", "review")[status])
                self.assertEqual(
                    (result["declared"]["verdict"], result["selected"]["verdict"]), (declared, selected)
                )
                self.assertEqual((result["fetched_rows"], result["probe_selects"]), (rows, probes))
                if mode != "broken":
                    self.assertEqual((result["reply"], result["selects"]), ("match", 1))

    def test_default_and_invalid_arguments(self):
        self.assertEqual(self.launch().returncode, 0)
        self.assertEqual(self.launch("private-input").returncode, 2)


if __name__ == "__main__":
    unittest.main()
