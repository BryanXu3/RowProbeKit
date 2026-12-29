"""Portable regression checks for the transfer evidence, independent of Django."""

import json
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from integrations.drf_orders import audit


class ArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = audit.read(audit.HERE / "results.json")
        cls.cost = audit.read(audit.HERE / "cost.json")
        cls.oscar = audit.read(audit.OSCAR)

    def test_reconstruct_without_runtime(self):
        before = deepcopy(self.results)
        self.assertIsNone(audit.validate(self.results, self.cost, self.oscar))
        self.assertEqual(self.results, before)
        audit_command = [sys.executable, "-ISB", str(audit.HERE / "audit.py"), "--check"]
        self.assertEqual(
            subprocess.run(audit_command, check=False, capture_output=True, timeout=30).returncode, 0
        )

    def test_after_render_blind_spot_and_partial_loss(self):
        cases = self.results["endpoints"]["list"]
        late = cases["after_render"]["checks"]["combined"]
        self.assertEqual(late["rebound"], {"pass": 12, "fail": 0, "review": 0})
        partial = cases["partial_swap"]["checks"]["combined"]
        self.assertEqual(partial["rebound"], {"pass": 0, "fail": 6, "review": 6})
        self.assertEqual(partial["requests"]["fail"], 6)

    def test_no_sensitive_payloads_or_wrong_denominators(self):
        for path, value in (
            (("detail", "native", "requests"), 925),
            (("detail", "extra_read", "extra_models"), 0),
            (("detail", "equal_swap", "sql", "pairs"), 12),
            (("list", "native", "sql", "pairs_with_delta"), False),
            (("list", "partial_swap", "recorded_prices"), 47),
            (("list", "renderer_equal", "checks", "combined", "cells", "review"), 12),
            (("list", "after_render", "checks", "combined", "rebound", "fail"), 12),
            (("detail", "missing_event", "body"), "do not include"),
        ):
            with self.subTest(path=path):
                data = deepcopy(self.results)
                node = data["endpoints"]
                for key in path[:-1]:
                    node = node[key]
                node[path[-1]] = value
                with self.assertRaises(ValueError) as exc:
                    audit.validate(data, self.cost, self.oscar)
                self.assertNotIn("do not include", str(exc.exception))

    def test_timing_schema_and_paired_differences(self):
        for key, value in (
            ("samples_ns", [[1, True]] * 6),
            ("samples_ns", [[1, 2]] * 5),
            ("requests_per_batch", 926),
            ("median_paired_delta_ns", 0),
            ("median_observed_ns", float("inf")),
        ):
            data = deepcopy(self.cost)
            data["endpoints"]["list"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                audit.validate(self.results, data, self.oscar)

    def test_html_and_api_arms_cannot_drift_apart(self):
        data = deepcopy(self.oscar)
        data["arms"]["equal_swap"]["confirmed_swapped_cells"] = 11
        with self.assertRaises(ValueError):
            audit.validate(self.results, self.cost, data)
        data = deepcopy(self.oscar)
        data["arms"]["native"]["row_verdicts"]["pass"] = 925
        with self.assertRaises(ValueError):
            audit.validate(self.results, self.cost, data)

    def test_duplicate_member_is_invalid(self):
        with self.assertRaises(ValueError):
            json.loads('{"pass":1,"pass":2}', object_pairs_hook=audit.unique)


if __name__ == "__main__":
    unittest.main()
