"""Native cache controls run in a private Django interpreter."""

import json
import subprocess
import sys
import unittest
from collections import Counter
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

from integrations.drf_orders.latest import audit, native, service  # noqa: E402

shift, jobs = native.plan(invoices)


class NativeTests(unittest.TestCase):
    def setUp(self):
        settings = override_settings(ROOT_URLCONF=service.__name__)
        settings.enable()
        self.addCleanup(settings.disable)
        self.addCleanup(service.store.clear)

    def test_match_both_marginals(self):
        self.assertEqual(shift, 13)
        left, right = jobs["equal"], jobs["different"]
        for side in ("warm", "target"):
            self.assertEqual(
                Counter(getattr(j, side) for j in left), Counter(getattr(j, side) for j in right)
            )
        self.assertEqual(len(set(right)), 52)
        self.assertTrue(all(j.warm.pence != j.target.pence for j in right))
        self.assertTrue(all(native.Session(j.target, j.warm, True) in left for j in left))

    def test_same_bytes_different_source(self):
        job = jobs["equal"][0]
        with patch.object(service.Latest, "scoped", False):
            first, hit = native.session(job, True)
        _, isolated = native.session(job, True)
        self.assertEqual(first.content, hit.content)
        self.assertEqual(hit.content, isolated.content)
        self.assertEqual((hit.source, isolated.source), (job.warm.order, job.target.order))
        self.assertEqual((hit.selects, isolated.selects), (0, 1))
        self.assertEqual(native.score(hit, job), "fail")
        self.assertEqual(native.score(hit, job, hide_hit=True), "review")
        self.assertEqual(native.score(replace(hit, source=None), job), "review")
        self.assertEqual(native.score(isolated, job), "pass")
        self.assertEqual(set(json.loads(hit.content)), {"pence"})

    def test_untagged_hit_stays_missing(self):
        row = jobs["repeat"][0].warm
        with patch("integrations.drf_orders.observer.Trace.source", return_value=None):
            first = native.call(row, True, True)
        second = native.call(row, True, True)
        self.assertIsNone(first.source)
        self.assertIsNone(second.source)
        self.assertEqual(second.cache, "hit")
        self.assertEqual(native.score(second, jobs["repeat"][0]), "review")

    def test_denial_and_anonymous_never_write(self):
        row = jobs["cold"][0].target
        for early in (False, True):
            with patch.object(service.Latest, "early", early):
                probe = native.call(row, False, True)
                self.assertEqual(probe.status, 403)
                self.assertFalse(probe.wrote)
                self.assertEqual(probe.loaded, int(not early))
                self.assertEqual(native.call(row, True, True).cache, "miss")
                with patch.object(service.store, "get", side_effect=AssertionError("cache reached")):
                    self.assertEqual(APIClient().get("/latest/").status_code, 403)
                service.store.clear()

    def test_all_controls_on_one_session_with_reset(self):
        snapshot = audit.checked()["policies"]
        for policy, scenarios in snapshot.items():
            for scenario, row in scenarios.items():
                with self.subTest(policy=policy, scenario=scenario):
                    one = native.replay(policy, jobs[scenario][:1])
                    self.assertEqual({k: v * row["requests"] for k, v in one.items()}, row)
                    self.assertTrue(service.Latest.early and service.Latest.scoped)

    def test_verify_export_and_exit(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "case.json"
            cmd = [
                sys.executable,
                "-IB",
                str(Path(__file__).with_name("run.py")),
                "--case",
                "shared",
                "equal",
            ]
            row = subprocess.run(cmd, capture_output=True, timeout=30, check=False)
            self.assertEqual(row.returncode, 1)
            for body, expected in ((row.stdout, 1), (b'{"hits": 52}', 2), (b'{"a":1,"a":2}', 2)):
                path.write_bytes(body)
                result = subprocess.run(
                    [*cmd, "--verify", str(path)], capture_output=True, timeout=30, check=False
                )
                self.assertEqual(result.returncode, expected)


if __name__ == "__main__":
    unittest.main()
