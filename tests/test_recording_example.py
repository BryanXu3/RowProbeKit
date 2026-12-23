"""Exercise the standalone recorder and the checkout CLI together."""

import importlib.util
import json
import os
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("recordings", ROOT / "examples/recordings.py")
recordings = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(recordings)


class RecordingExampleTests(unittest.TestCase):
    def command(self, *args, status=0):
        run = subprocess.run(
            [sys.executable, "-B", *args],
            cwd=ROOT,
            env={key: value for key, value in os.environ.items() if key != "PYTHONPATH"},
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(run.returncode, status, run.stderr or run.stdout)
        return run

    def test_two_real_rounds_and_data_layer_evidence(self):
        with patch.object(recordings, "checkout_status", wraps=recordings.checkout_status) as lookup:
            calls = recordings.record("candidate")["calls"]
        self.assertEqual(lookup.call_count, 8)
        for index, call in enumerate(calls):
            self.assertEqual(call["round"], 1 + index // 4)
            if call["world"] == "guest":
                self.assertEqual((call["result"], call["reply"], call["picked"]), ("refuse", None, []))
            else:
                self.assertEqual(call["picked"], ["west_drill", "east_drill"])
                expected = "issued" if call["world"] == "east_loan" else "available"
                self.assertEqual((call["result"], call["reply"]), ("return", {"status": expected}))

    def test_observations_come_from_fixture_and_missing_trace_stays_missing(self):
        case = deepcopy(recordings.CASE)
        base, *_, guest = case["worlds"]
        base["fixture"]["rows"][1].update(record="new_drill", status="repair")
        call = recordings.record_call("accepted", case, base, 1)
        self.assertEqual(call["reply"], {"status": "repair"})
        self.assertEqual(call["picked"], ["new_drill"])
        for world in (base, guest):
            untraced = recordings.record_call("accepted", case, world, 1, observe=False)
            self.assertIsNone(untraced["picked"])

    def test_replay_detects_extra_rows_despite_identical_replies(self):
        with TemporaryDirectory() as temp:
            out = Path(temp) / "log-demo"
            self.command("examples/recordings.py", "--out", out)
            self.assertEqual({p.stem for p in out.iterdir()}, {"plan", "accepted", "candidate", "fixed"})
            if os.name == "posix":
                self.assertEqual(out.stat().st_mode & 0o777, 0o700)
                for path in out.iterdir():
                    self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            replay = ("run.py", "replay", out / "plan.json", out / "accepted.json")
            bad = json.loads(self.command(*replay, out / "candidate.json", "--json", status=1).stdout)
            self.assertEqual(bad["verdict"], "fail")
            case = bad["behavior"]["cases"][0]
            self.assertEqual(set(case["output_delta"].values()), {"same"})
            self.assertEqual(
                case["after"]["findings"],
                [{"probe": name, "code": "SOURCE_MISMATCH"} for name in ("base", "west_loan", "east_loan")],
            )
            fixed = self.command(
                *replay, out / "fixed.json", "--expect-lock", bad["approval_sha256"], "--json"
            )
            self.assertEqual(json.loads(fixed.stdout)["verdict"], "pass")

    def test_refuses_existing_directory_and_preserves_contents(self):
        with TemporaryDirectory() as temp:
            out = Path(temp) / "existing"
            out.mkdir()
            error = self.command("examples/recordings.py", "--out", out, status=2)
            self.assertIn("new writable output directory", error.stderr)
            self.assertEqual(list(out.iterdir()), [])
            plan = out / "plan.json"
            plan.write_bytes(b"keep")
            self.command("examples/recordings.py", "--out", out, status=2)
            if os.name == "posix":
                link = Path(temp) / "linked"
                link.symlink_to(out, target_is_directory=True)
                self.command("examples/recordings.py", "--out", link, status=2)
            self.assertEqual(list(out.iterdir()), [plan])
            self.assertEqual(plan.read_bytes(), b"keep")
