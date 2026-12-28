"""Private input identity is stronger than equality of redacted history receipts."""

import hashlib
import json
import os
import stat
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from rowprobekit import HistoryTrial, canonical, load, ok
from rowprobekit.cli import main


class HistoryInputsTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory(prefix="history inputs ")))
        self.files = [root / name for name in ("plan.json", "before.json", "after.json")]
        self.lock = root / "private.json"
        self.out = root / "receipt"
        self.report = self.out / "history.json"
        plan = {
            "format": "rowprobekit/history-plan-v1",
            "name": "Museum",
            "steps": [
                {
                    "id": wing,
                    "request": {"wing": wing},
                    "expect": {"status": "private-exhibit"},
                    "sources": ["private-" + wing],
                }
                for wing in ("East", "West")
            ],
            "paths": [["East", "West"]],
        }

        def read(request):
            return ok({"status": "private-exhibit"}, ["private-" + request["wing"]])

        trial = HistoryTrial(plan)
        before = trial.capture("old", lambda: read)
        self.after = trial.capture("new", lambda: read)
        for path, value in zip(self.files, (plan, before, self.after), strict=True):
            path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")

    def call(self, *args, status=0, replay=True):
        stdout, stderr = StringIO(), StringIO()
        files = self.files if replay else []
        with redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                code = main(["history", *map(str, [*files, *args])])
            except SystemExit as exc:  # argparse rejects mutually exclusive switches.
                code = exc.code
        self.assertEqual(code, status, stderr.getvalue())
        self.assertNotIn("private-", stdout.getvalue() + stderr.getvalue())

    def test_distinct_wrong_sources_have_the_same_receipt_but_different_inputs(self):
        last = self.after["runs"][-1]["results"][-1]
        last["sources"] = ["private-East"]
        self.files[2].write_bytes(canonical(self.after))
        self.call("--write-lock", self.lock, "--out", self.out, status=1)
        self.call("--expect-lock", self.lock, "--verify", self.report, status=1)
        self.assertEqual(
            load(self.report)["paths"][-1]["after"][1][-1], {"reply": "match", "origin": "different"}
        )
        last["sources"] = ["private-North"]
        self.files[2].write_bytes(canonical(self.after))
        self.call("--verify", self.report, status=1)
        self.call("--expect-lock", self.lock, "--verify", self.report, status=2)

    def test_lock_binds_exact_file_bytes_and_the_canonical_receipt(self):
        self.call("--write-lock", self.lock, "--out", self.out)
        self.assertEqual(load(self.lock)["format"], "rowprobekit/history-inputs-v1")
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(self.lock.stat().st_mode), 0o600)
        lock = self.lock.read_text(encoding="utf-8")
        self.assertNotIn("private-", lock)
        self.assertIn(hashlib.sha256(canonical(load(self.report))).hexdigest(), lock)
        public = "".join(f.read_text(encoding="utf-8") for f in self.out.iterdir())
        self.assertNotIn("private-", public)
        for path in self.files:
            with self.subTest(file=path.name):
                original = path.read_bytes()
                digest = hashlib.sha256(original).hexdigest()
                self.assertIn(digest, lock)
                self.assertNotIn(digest, public)
                path.write_bytes(original + b" ")
                self.call("--verify", self.report)
                self.call("--expect-lock", self.lock, status=2)
                path.write_bytes(original)
        self.call("--expect-lock", self.lock)
        self.call("--expect-lock", self.lock, "--outputs-only", status=2)

    def test_review_stays_review_without_receipt_files(self):
        del self.after["runs"][-1]["results"][-1]["sources"]
        self.files[2].write_bytes(canonical(self.after))
        self.call("--write-lock", self.lock, status=3)
        self.call("--expect-lock", self.lock, status=3)
        self.assertFalse(self.out.exists())

    def test_private_lock_stays_outside_existing_reports(self):
        self.call("--out", self.out)
        saved = {p: p.read_bytes() for p in self.out.iterdir()}
        child = self.out / "private-child"
        child.mkdir()
        later = self.out.with_name("later")
        for folder, options in (
            (self.out, ("--verify", self.report)),
            (child, ()),
            (child, ("--out", later)),
        ):
            with self.subTest(folder=folder, options=options):
                lock = folder / "private-lock.json"
                self.call(*options, "--write-lock", lock, status=2)
                self.assertFalse(lock.exists())
                self.assertFalse(later.exists())
        self.assertEqual(set(self.out.rglob("*")), {*saved, child})
        for path, original in saved.items():
            self.assertTrue(path.read_bytes() == original, path.name)

    def test_lock_rejects_an_alias_of_an_existing_report(self):
        self.call("--out", self.out)
        alias = self.out.with_name("shortcut")
        try:
            alias.symlink_to(self.out, target_is_directory=True)
        except (OSError, NotImplementedError):
            alias = self.out / ".." / self.out.name
        self.call("--verify", alias / "history.json", "--write-lock", alias / "lock.json", status=2)
        self.assertFalse((self.out / "lock.json").exists())

    def test_lock_next_to_a_copied_history_file_is_allowed(self):
        self.call("--out", self.out)
        copy = self.lock.with_name("history.json")
        copy.write_bytes(self.report.read_bytes())
        self.call("--verify", copy, "--write-lock", self.lock)
        self.call("--verify", copy, "--expect-lock", self.lock)

    def test_private_lock_needs_replay_inputs_and_an_exclusive_destination(self):
        self.call("--write-lock", self.lock, replay=False, status=2)
        self.assertFalse(self.lock.exists())
        self.out.mkdir()
        self.call("--write-lock", self.out / "lock.json", "--out", self.out, status=2)
        self.assertEqual(list(self.out.iterdir()), [])
        self.call("--write-lock", self.lock)
        self.call("--expect-lock", self.lock, replay=False, status=2)
        other = self.lock.with_name("other.json")
        self.call("--expect-lock", self.lock, "--write-lock", other, status=2)
        self.assertFalse(other.exists())
        self.lock.write_bytes(b"keep")
        self.call("--write-lock", self.lock, status=2)
        self.assertEqual(self.lock.read_bytes(), b"keep")
