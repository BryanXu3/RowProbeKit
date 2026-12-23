"""Exercise the typed channel and the actual repository-owned synthetic view."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from experiments.catalog.catalog import MANIFEST, lookup
from integrations.catalog_mcp import run
from rowprobekit import save_report


class CatalogIntegration(unittest.IsolatedAsyncioTestCase):
    async def test_three_fresh_runs_match_controls(self):
        observed = []
        args = MANIFEST["cases"][0]["args"]

        def counting_lookup(probe, payload, *, raw):
            observed.append((probe, payload, raw))
            return lookup(probe, payload, raw=raw)

        with patch.object(run, "lookup", side_effect=counting_lookup):
            summary, reports = await run.experiment()
        self.assertEqual(summary, json.loads(run.OUTPUT.read_bytes()))
        expected = [
            (probe, args, raw)
            for raw in (False, True, False)
            for _ in range(2)
            for probe in ("base", "prefix", "suffix")
        ]
        self.assertEqual(observed, expected)
        self.assertEqual(
            [(r["verdict"], r["cases"][0]["transition"]) for r in reports.values()],
            [("fail", "regression"), ("pass", "fixed"), ("pass", "stable")],
        )
        self.assertEqual(
            reports["change"]["cases"][0]["after"]["findings"],
            [
                {"code": "VALUE_MISMATCH", "probe": "base"},
                {"code": "INVARIANT_CHANGED", "probe": "prefix"},
                {"code": "VALUE_MISMATCH", "probe": "suffix"},
            ],
        )
        private = {
            lookup(probe, args, raw=raw)["phone"]
            for probe in ("base", "suffix", "prefix")
            for raw in (True, False)
        }
        with tempfile.TemporaryDirectory() as output:
            for name, report in reports.items():
                save_report(report, Path(output) / name)
            for f in Path(output).glob("*/*"):
                text = f.read_text(encoding="utf-8")
                for number in private:
                    self.assertNotIn(number, text)

    async def test_stops_when_definition_drifts(self):
        original = run.fixture

        def changed(probe, *, raw):
            server = original(probe, raw=raw)
            if raw:

                @server.tool()
                async def auxiliary() -> str:
                    """Dummy second definition to invalidate the control."""
                    return "extra"

            return server

        with patch.object(run, "fixture", side_effect=changed), self.assertRaises(ValueError):
            await run.experiment()
