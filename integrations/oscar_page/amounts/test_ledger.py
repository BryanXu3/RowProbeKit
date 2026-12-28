"""Independent counts and targeted live checks for the frozen, aggregate-only study."""

import io
import json
import sys
import unittest
from collections import Counter
from contextlib import redirect_stderr
from math import comb
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from integrations.oscar_page.amounts import ledger_study as study


class LedgerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        study.run.prepare()
        from integrations.oscar_orders.business import Sample
        from integrations.oscar_page.study import open_store, visits

        cls.sample = Sample()
        cls.plan = visits(cls.sample)
        cls.store = open_store(cls.sample)

    def test_group_counts_and_sql_oracle(self):
        # Independently partition the frozen bills, including the final partial page.
        groups = {arm: [] for arm in study.ARMS}
        equal = total = 0
        for bills in self.sample.bills.values():
            for offset in range(0, len(bills), 20):
                page = bills[offset : offset + 20]
                sizes = Counter(row["pence"] for row in page)
                n = len(page)
                equal += sum(comb(k, 2) for k in sizes.values())
                total += comb(n, 2)
                groups["native"].append(n)
                if len(sizes) < n:
                    groups["equal_swap"].append(n)
                if len(sizes) > 1:
                    groups["different_swap"].append(n)
        report = json.loads(study.OUTPUT.read_bytes())
        self.assertEqual(
            report["sample"]["within_page_pairs"], {"equal": equal, "different": total - equal}
        )
        for arm, sizes in groups.items():
            row = report["arms"][arm]
            self.assertEqual((row["pages"], row["bound_sources"]), (len(sizes), sum(sizes)))
            expected = 0 if arm == "native" else 2 * len(sizes)
            self.assertEqual(row["confirmed_swapped_cells"], expected)
            self.assertEqual(row["row_verdicts"]["fail"], expected)
            visible = 0 if arm == "different_swap" else len(sizes)
            self.assertEqual(row["pages_matching_ledger"], visible)
            self.assertEqual(row["pages_matching_planned_display"], len(sizes))
            sql = row["sql"]
            self.assertEqual(sql["requests_each"], 2 * len(sizes))
            self.assertEqual(sql["pairs_with_delta"], 0)
            for label in ("plain", "observed"):
                self.assertEqual(sql[label + "_selects"], 2 * (12 * len(sizes) + sum(sizes)))
                self.assertEqual(sql["max_" + label + "_selects"], 12 + max(sizes))

    def test_lexicographic_selection_no_cross_page_pairing(self):
        def page(*amounts):
            return SimpleNamespace(bills=[{"pence": n} for n in amounts])

        plan = [page(1, 2, 2, 1, 2), page(2), page(), page(1, 1, 1)]
        arms, pairs = study.schedule(plan)
        self.assertEqual(pairs, {"equal": 7, "different": 6})
        self.assertEqual(arms["equal_swap"], [(plan[0], (0, 3)), (plan[3], (0, 1))])
        self.assertEqual(arms["different_swap"], [(plan[0], (0, 1))])
        with self.assertRaises(ValueError):
            study.schedule([page(True, 1)])
        empty = study.aggregate([], [])
        self.assertEqual(empty["pages"], 0)
        self.assertIsNone(empty["sql"]["max_delta"])

    def test_real_equal_pair_and_sqlite_counter(self):
        from django.db import connection

        jobs, _ = study.schedule(self.plan)
        job, pair = jobs["equal_swap"][0]
        clients = self.store.client(job.buyer), self.store.client(job.buyer)
        count = 0

        def tally(statement):
            nonlocal count
            count += statement.lstrip().upper().startswith("SELECT ")

        connection.connection.set_trace_callback(tally)
        try:
            row = study.capture(job, self.sample.bills[job.buyer], pair, clients, True)
        finally:
            connection.connection.set_trace_callback(None)
        self.assertEqual(count, row["plain"] + row["observed"])
        self.assertTrue(row["control_match"] and row["ledger_match"])
        self.assertEqual(row["crossed"], 2)
        self.assertEqual(study.page_status(row), "fail")
        self.assertFalse(connection.execute_wrappers)

    def test_missing_table_denominator_and_disagreeing_passes(self):
        job = self.plan[0]
        cells = [("unknown", "table", None)] * len(job.bills)
        reads = SimpleNamespace(selects=0)
        with patch.object(study.run, "paired", return_value=(None, reads, reads, cells)):
            row = study.capture(job, self.sample.bills[job.buyer], None, (), False)
        result = study.aggregate([row], [row])
        self.assertEqual(result["unknown_reasons"], {"table": len(job.bills)})
        self.assertEqual(result["bound_sources"], 0)
        self.assertEqual(result["missing_tables"], 1)
        self.assertEqual(result["page_verdicts"]["unknown"], 1)
        with self.assertRaises(ValueError):
            study.aggregate([row], [dict(row, observed=1)])

    def test_cli_error_does_not_disclose_render_exception(self):
        stderr = io.StringIO()
        with (
            patch.object(sys, "argv", ["ledger_study.py"]),
            patch.object(study, "measure", side_effect=RuntimeError("private renderer input")),
            redirect_stderr(stderr),
        ):
            self.assertEqual(study.main(), 2)
        self.assertNotIn("private", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
