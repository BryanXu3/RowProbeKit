"""Generate and recheck local Oscar reports without configuring Django in the test runner."""

import json
import subprocess
import sys
import unittest
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

with patch.object(sys, "path", sys.path.copy()):
    from scripts import try_shop


class LocalReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # test_shop opens its own in-memory Oscar shop in the discovery process.
        capture = "import json\nfrom scripts.try_shop import run\nprint(json.dumps(run()))"
        data = subprocess.check_output([sys.executable, "-B", "-c", capture], cwd=try_shop.ROOT, timeout=60)
        cls.reports, cls.stats = json.loads(data)

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.folder = try_shop.prepare(self.root / "local review")
        try_shop.write(self.folder, self.reports, self.stats)

    def snapshot(self):
        result = {}
        for path in self.root.rglob("*"):
            if path.is_symlink():
                content = path.readlink()
            else:
                content = path.read_bytes() if path.is_file() else None
            result[path] = path.lstat().st_mtime_ns, content
        return result

    def verify(self, error=None):
        before = self.snapshot()
        # A fresh run will have different timings, even with identical inputs.
        replay = dict(self.stats, setup_ms=1.23, trial_ms=4.56)
        with self.assertRaisesRegex(ValueError, error) if error else nullcontext():
            try_shop.verify(self.folder, self.reports, replay)
        self.assertEqual(self.snapshot(), before)

    def test_complete_review_and_four_decisions(self):
        self.assertEqual((self.stats["calls"], self.stats["selects"]), (32, 30))
        for folder, code, reply_only, verdict in (
            ("amount", "v01", True, "pass"),
            ("source", "v01", False, "fail"),
            ("repair", "v12", False, "pass"),
            ("unknown", "v09", False, "review"),
        ):
            case = self.folder / folder
            self.assertEqual(
                {p.name for p in case.iterdir()}, {"history.json", "index.html", "summary.md", "junit.xml"}
            )
            report = json.loads((case / "history.json").read_bytes())
            self.assertEqual(
                (report["after"], report["outputs_only"], report["verdict"]), (code, reply_only, verdict)
            )
        self.verify()
        (self.folder / ".DS_Store").touch()
        (self.folder / "source/.DS_Store").touch()
        self.verify()

    def test_existing_output_stops_before_querying(self):
        before = self.snapshot()
        with (
            patch.object(sys, "argv", ["try_shop.py", "--out", str(self.folder)]),
            patch.object(try_shop, "run") as run,
            self.assertRaisesRegex(SystemExit, "已有结果不会被覆盖"),
        ):
            try_shop.main()
        run.assert_not_called()
        self.assertEqual(self.snapshot(), before)

    def test_same_size_edits_to_each_format(self):
        for name, old, new in (
            ("index.html", b"v01", b"v12"),
            ("amount/history.json", b'"v01"', b'"v12"'),
            ("source/index.html", b"v01", b"v12"),
            ("repair/summary.md", b"PASS", b"FAIL"),
            ("unknown/junit.xml", b'errors="3"', b'errors="0"'),
        ):
            with self.subTest(name=name):
                path = self.folder / name
                data = path.read_bytes()
                self.assertIn(old, data)
                self.assertEqual(len(old), len(new))
                path.write_bytes(data.replace(old, new, 1))
                self.verify("Report content changed")
                path.write_bytes(data)

    def test_counts_and_duplicate_metadata_fields(self):
        path = self.folder / "run.json"
        raw = path.read_bytes()
        for old, new in (
            (b'"calls": 32', b'"calls": 31'),
            (b'"selects": 30', b'"selects": 31'),
            (b'"selects": 6', b'"selects": 8'),
            (b'"calls": 32', b'"calls": 32, "calls": 32'),
        ):
            with self.subTest(new=new):
                self.assertIn(old, raw)
                path.write_bytes(raw.replace(old, new, 1))
                self.verify("Different sample, dependencies or query counts")

    def test_invalid_timings_fail_before_rendering(self):
        for key in ("setup_ms", "trial_ms"):
            for value in (True, 1, 0.0, -1.0, 86_400_000.0, 1.234, float("nan"), float("inf")):
                with self.subTest(key=key, value=value):
                    raw = try_shop.metadata({**self.stats, key: value})
                    (self.folder / "run.json").write_text(raw, encoding="utf-8")
                    self.verify("Invalid timing")

    def test_extra_directories_and_missing_file(self):
        for name in ("extra", "source/extra"):
            with self.subTest(name=name):
                extra = self.folder / name
                extra.mkdir()
                self.verify("Unexpected report entry")
                extra.rmdir()
        (self.folder / "unknown/summary.md").unlink()
        self.verify("Incomplete report")

    def test_links_to_unchanged_files_or_directories(self):
        for name in ("run.json", "source", "amount/history.json"):
            with self.subTest(name=name):
                path = self.folder / name
                moved = path.rename(self.root / "original")
                path.symlink_to(moved, target_is_directory=moved.is_dir())
                self.verify("Unexpected symbolic link")
                path.unlink()
                moved.rename(path)


if __name__ == "__main__":
    unittest.main()
