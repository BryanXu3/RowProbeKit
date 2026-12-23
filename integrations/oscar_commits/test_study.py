"""Test the scoring boundary without Django or external data."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import get_ident

from integrations.oscar_commits.study import ROOT, _observation, _once, allocate, check_rows, evaluate
from integrations.oscar_freshness.service import windows
from rowprobekit import load


class Ledger:
    def __init__(self, entries):
        self.entries = entries
        self.latest_orders = set()
        self.inserts = self.selects = 0
        self.worker_id = None

    def count(self):
        return len(self.entries) + len(self.latest_orders)

    def latest(self, index):
        self.worker_id = get_ident()
        self.selects += 1
        _, old, new = self.entries[index - 1]
        if index in self.latest_orders:
            return f"h{index:04d}-last", new
        return f"h{index:04d}-prev", old

    def place(self, index, callback, *, rollback):
        self.inserts += 1
        if not rollback:
            self.latest_orders.add(index)
            callback()


class OrderScoring(unittest.TestCase):
    def test_ledger_receipts(self):
        items = [[1, 300, 300], [10, 500, 1200]]
        ledger = Ledger(allocate(items))
        out = evaluate(items, ledger)
        self.assertEqual(out["initial"], 48)
        self.assertEqual(ledger.count(), 84)
        self.assertEqual(ledger.inserts, 48)
        rows = out["cases"]["overlap"]
        self.assertEqual((rows["evict"]["stale"], rows["evict"]["hidden"]), (2, 1))
        self.assertEqual(rows["guard"]["discarded"], 4)
        self.assertEqual(rows["guard"]["stale"], 0)
        self.assertEqual(out["cases"]["missing"]["guard"]["stale"], 2)
        self.assertEqual(out["cases"]["rollback"]["evict"]["callbacks"], 0)

    def test_commit_failure_cannot_strand_the_read(self):
        class Failed(Ledger):
            def place(self, index, callback, *, rollback):
                raise RuntimeError("fixture write failed")

        with ThreadPoolExecutor(max_workers=1) as pool:
            with self.assertRaisesRegex(RuntimeError, "fixture write failed"):
                _once(pool, Failed([[1, 20, 100]]), 1, "overlap", "guard")
            self.assertTrue(pool.submit(lambda: True).result(timeout=3))

    def test_alias_matches_the_physical_buyer(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            _observation(1, ("h0002-prev", 55))

    def test_checked_totals(self):
        rows = load(ROOT / "results.json")
        entries = windows()
        check_rows(rows, entries)
        for case, variant, key in (
            ("overlap", "guard", "selects"),
            ("ordinary", "direct", "inserts"),
            ("missing", "evict", "hidden"),
            ("rollback", "guard", "callbacks"),
        ):
            bad = deepcopy(rows)
            bad["cases"][case][variant][key] += 1
            with self.assertRaises(ValueError):
                check_rows(bad, entries)
