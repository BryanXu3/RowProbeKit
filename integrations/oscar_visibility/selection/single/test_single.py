"""Use genuine Oscar reads and Django template rendering in an isolated local store."""

import json
import sys
import unittest
from contextlib import nullcontext, redirect_stdout
from io import StringIO
from itertools import product
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from integrations.oscar_visibility.selection.single import run


class SingleSessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shop = cls.enterClassContext(run.open_store())
        cls.data = run.measure(cls.shop)
        cls.rows = {(r["case"], r["mode"]): r for r in cls.data["rows"]}

    def test_one_lookup_one_render_no_reference_session_or_oracle(self):
        with (
            patch.object(run.paired, "pair", side_effect=AssertionError) as paired,
            patch.object(run.paired, "mark_display", side_effect=AssertionError) as marker,
            patch.object(run.card, "render", wraps=run.card.render) as render,
        ):
            result, costs = run.one(self.shop, "equal", "normal")
        paired.assert_not_called()
        marker.assert_not_called()
        self.assertEqual((result["lookups"], render.call_count, costs["probe"]), (1, 1, 1))
        self.assertEqual((result["verdict"], result["fetched_rows"], costs["lookup"]), ("pass", 2, 2))

    def test_two_distinct_failures_behind_the_same_amount(self):
        display = self.rows["equal", "wrong_display"]
        claim = self.rows["equal", "wrong_claim"]
        self.assertEqual((display["finding"], display["selected"]), ("wrong_selection", "wrong_origin"))
        self.assertEqual((claim["finding"], claim["declared"]), ("wrong_claim", "wrong_origin"))
        self.assertEqual((display["declared"], claim["selected"]), ("current", "current"))
        for row in (display, claim):
            self.assertEqual((row["single"], row["fetched_rows"]), ("fail", 2))
            self.assertEqual((row["probe_selects"], row["paired_probes"]), (1, 2))

    def test_missing_or_ambiguous_evidence_and_genuine_reuse(self):
        for case in run.paired.CASES:
            missing = self.rows[case, "missing_rows"]
            self.assertEqual(
                (missing["single"], missing["finding"], missing["probe_selects"]),
                ("review", "fetch_unknown", 0),
            )
            self.assertEqual(self.rows[case, "substitute"]["single"], "review")
            self.assertEqual(self.rows[case, "reuse"]["finding"], "reuse_possible")
            self.assertEqual(self.rows[case, "broken"]["single"], "error")
        self.assertEqual(self.rows["equal", "hidden"]["single"], "review")
        self.assertEqual(self.rows["different", "hidden"]["single"], "fail")
        self.assertEqual(self.rows["different", "hidden"]["declared"], "wrong_reply")

    def test_exit_code_tracks_the_live_case_instead_of_snapshot_agreement(self):
        for mode, verdict, code in (
            ("normal", "pass", 0),
            ("wrong_display", "fail", 1),
            ("hidden", "review", 3),
            ("broken", "error", 2),
        ):
            output = StringIO()
            with (
                patch.object(run, "open_store", return_value=nullcontext(self.shop)),
                patch.object(sys, "argv", ["run.py", "--case", "equal", mode]),
                redirect_stdout(output),
            ):
                self.assertEqual(run.main(), code)
            data = json.loads(output.getvalue())
            self.assertEqual((data["lookups"], data["verdict"]), (1, verdict))
            self.assertNotRegex(output.getvalue(), "unit-|fixture-|4200|5700|SELECT|GBP|sqlite3")

    def test_costs_and_saved_diagnostics(self):
        self.assertEqual(set(self.rows), set(product(run.paired.CASES, run.paired.MODES)))
        self.assertEqual(self.data["verdicts"], {"pass": 2, "fail": 9, "review": 5, "error": 2})
        for row in self.rows.values():
            self.assertEqual(row["paired"], row["single"])
            self.assertLessEqual(row["probe_selects"], 1)
        original, current = self.data["costs"]["paired"], self.data["costs"]["single"]
        for field, old, new in (
            ("sessions", 72, 36),
            ("first", 144, 72),
            ("writer", 72, 36),
            ("lookup", 128, 64),
            ("probe", 48, 28),
            ("marker_renders", 64, 0),
            ("total_selects", 392, 200),
        ):
            self.assertEqual((original[field], current[field]), (old, new))
        text = run.paired.encode(self.data)
        self.assertEqual(text.encode(), run.OUTPUT.read_bytes())
        self.assertNotIn(self.shop.reader.settings_dict["NAME"], text)
        self.assertNotRegex(text, "unit-|fixture-|4200|5700|SELECT|GBP|sqlite3")


if __name__ == "__main__":
    unittest.main()
