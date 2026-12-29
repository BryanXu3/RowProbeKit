"""Guard the actual cache hit, the ordered scope and both missing-evidence cases."""

import json
import subprocess
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from integrations.drf_orders.protocol import configure, schedule  # noqa: E402

invoices, _ = schedule()
configure(invoices)

from django.test import override_settings  # noqa: E402
from rest_framework.test import APIClient  # noqa: E402

from integrations.drf_orders.windows import native  # noqa: E402

jobs = native.plan(invoices)


class WindowNativeTests(unittest.TestCase):
    def setUp(self):
        settings = override_settings(ROOT_URLCONF="integrations.drf_orders.windows.service")
        settings.enable()
        self.addCleanup(settings.disable)
        self.addCleanup(native.store.clear)

    def test_ordered_visibility_in_both_directions(self):
        self.assertEqual(len(jobs["narrow"]), 750)
        self.assertEqual(len(jobs["repeat"]), 176)
        self.assertEqual(sum(s.warm.pence == s.target.pence for s in jobs["narrow"]), 4)
        for n, e in zip(jobs["narrow"], jobs["expand"], strict=True):
            self.assertEqual((n.warm, n.target), (e.target, e.warm))
            self.assertEqual(n.warm.buyer, n.target.buyer)
            self.assertEqual(e.visible, (n.warm.order, *n.visible))
            self.assertEqual(n.target.order, n.visible[0])
            self.assertLess(n.target.minute, n.warm.minute)
        with self.assertRaises(ValueError):
            native.plan([invoices[0], invoices[0]])

    def test_equal_bytes_do_not_prove_freshness_or_authorization(self):
        for change, finding in (("expand", "stale"), ("narrow", "outside")):
            job = next(s for s in jobs[change] if s.warm.pence == s.target.pence)
            with patch.object(native.WindowLatest, "key_by", "revision"):
                warm, hit = native.session(job, 1, True)
                _, miss = native.session(job, 2, True)
            self.assertEqual(warm.content, hit.content)
            self.assertEqual(hit.content, miss.content)
            self.assertEqual((hit.selects, miss.selects), (0, 1))
            self.assertEqual((hit.source, miss.source), (job.warm.order, job.target.order))
            self.assertEqual(native.score(job, hit)["source"], finding)
            self.assertEqual(native.score(job, miss)["verdict"], "pass")
            self.assertEqual(native.score(job, hit, hide_hit=True)["verdict"], "review")
            self.assertEqual(native.score(job, replace(hit, source=None))["verdict"], "review")
            self.assertEqual(native.score(job, miss, hide_hit=True)["verdict"], "pass")

    def test_missing_origin_never_inferred_from_selection(self):
        job = next(s for s in jobs["narrow"] if s.warm.pence == s.target.pence)
        with patch.object(native.WindowLatest, "key_by", "buyer"):
            with patch("integrations.drf_orders.observer.Trace.source", return_value=None):
                native.call(job.warm, 1, True)
            hit = native.call(job.target, 2, True)
        self.assertIsNone(hit.source)
        self.assertEqual(native.score(job, hit)["verdict"], "review")

    def test_early_denial_on_warm_entry(self):
        row = jobs["repeat"][0].target
        native.call(row, 1, True)
        with patch.object(native.store, "get", side_effect=AssertionError("cache reached")):
            blocked = native.call(row, 1, True, granted=False)
            self.assertEqual((blocked.status, blocked.cache, blocked.selects), (403, "skipped", 0))
            self.assertEqual(APIClient().get("/window/").status_code, 403)

    def test_stable_grant_and_needless_refresh(self):
        for key in native.KEYS:
            unchanged = native.replay(key, jobs["repeat"][:1], "held")
            bumped = native.replay(key, jobs["repeat"][:1], "bumped")
            self.assertEqual(unchanged["hits"], 1)
            self.assertEqual(bumped["selects"], int(key == "revision"))
            self.assertEqual(unchanged["combined_fail"] + bumped["combined_fail"], 0)
        self.assertEqual(native.WindowLatest.key_by, "cutoff")

    def test_exit_codes_and_export(self):
        run = [sys.executable, "-IB", str(Path(__file__).with_name("run.py")), "--case"]
        red = subprocess.run(
            [*run, "buyer", "expand", "held"], capture_output=True, check=False, timeout=45
        )
        self.assertEqual(red.returncode, 1)
        self.assertEqual(json.loads(red.stdout)["result"]["stale"], 750)
        green = [*run, "cutoff", "repeat", "bumped"]
        row = subprocess.run(green, capture_output=True, check=False, timeout=30)
        self.assertEqual(row.returncode, 0)
        with TemporaryDirectory() as directory:
            output = Path(directory) / "case.json"
            for payload, code in (
                (row.stdout, 0),
                (red.stdout, 2),
                (b'{"x":1,"x":1}', 2),
                (b" " * 8193, 2),
            ):
                output.write_bytes(payload)
                check = subprocess.run(
                    [*green, "--verify", str(output)], capture_output=True, check=False, timeout=30
                )
                self.assertEqual(check.returncode, code)


if __name__ == "__main__":
    unittest.main()
