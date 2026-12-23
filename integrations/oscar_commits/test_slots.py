"""Control the order of the commit callback and an in-flight cache fill."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Event
from unittest.mock import Mock

from integrations.oscar_commits.slots import EvictOnly, OrderCache

OLD = ("old", 1200)
NEW = ("new", 1200)  # Equal totals must not hide a stale invoice.
OTHER = ("other", 500)
TIMEOUT = 5


class SlotTests(unittest.TestCase):
    @contextmanager
    def paused_read(self, cache, *, fail=False):
        loaded, resume = Event(), Event()

        def load():
            snapshot = OLD
            loaded.set()
            self.assertTrue(resume.wait(TIMEOUT), "reader was never released")
            if fail:
                raise OSError("load failed")
            return snapshot

        with ThreadPoolExecutor(max_workers=1) as pool:
            reader = pool.submit(cache.read, 1, load)
            try:
                self.assertTrue(loaded.wait(TIMEOUT), "reader never loaded the invoice")
                yield
            finally:
                resume.set()
            if fail:
                with self.assertRaisesRegex(OSError, "load failed"):
                    reader.result(timeout=TIMEOUT)
            else:
                self.assertEqual(reader.result(timeout=TIMEOUT), OLD)

    def test_commit_after_fill_only_invalidates_the_target_buyer(self):
        for kind in (OrderCache, EvictOnly):
            with self.subTest(cache=kind.__name__):
                cache = kind()
                with self.paused_read(cache):
                    cache.invalidate(2)
                self.assertEqual(cache.read(1, self.fail), OLD)
                cache.read(2, lambda: OTHER)
                cache.invalidate(1)
                self.assertEqual(cache.read(1, lambda: NEW), NEW)
                self.assertEqual(cache.read(2, self.fail), OTHER)
                self.assertEqual(cache.discarded, 0)

    def test_commit_before_fill(self):
        for kind, expected, discards in ((OrderCache, NEW, 1), (EvictOnly, OLD, 0)):
            with self.subTest(cache=kind.__name__):
                cache = kind()
                with self.paused_read(cache):
                    cache.invalidate(1)
                load = Mock(return_value=NEW)
                self.assertEqual(cache.read(1, load), expected)
                self.assertEqual(cache.read(1, self.fail), expected)
                self.assertEqual(load.call_count, 1 if expected == NEW else 0)
                self.assertEqual(cache.discarded, discards)

    def test_late_fill_cannot_overwrite_a_new_invoice(self):
        cache = OrderCache()
        with self.paused_read(cache):
            cache.invalidate(1)
            self.assertEqual(cache.read(1, lambda: NEW), NEW)
        self.assertEqual(cache.read(1, self.fail), NEW)
        self.assertEqual(cache.discarded, 1)

    def test_capacity_eviction_detaches_pending_fill(self):
        cache = OrderCache(capacity=1)
        with self.paused_read(cache):
            cache.read(2, lambda: OTHER)
        self.assertEqual(cache.read(2, self.fail), OTHER)
        self.assertEqual(cache.discarded, 1)
        self.assertEqual(cache.read(1, lambda: NEW), NEW)

    def test_hit_protects_buyer_from_lru_eviction(self):
        for kind in (OrderCache, EvictOnly):
            with self.subTest(cache=kind.__name__):
                cache = kind(capacity=2)
                cache.read(1, lambda: OTHER)
                cache.read(2, lambda: OLD)
                self.assertEqual(cache.read(1, self.fail), OTHER)
                cache.read(3, lambda: ("third", 700))
                self.assertEqual(cache.read(1, self.fail), OTHER)
                self.assertEqual(cache.read(2, lambda: NEW), NEW)

    def test_failed_load_removes_only_its_own_slot(self):
        cache = OrderCache()
        with self.paused_read(cache, fail=True):
            cache.read(2, lambda: OTHER)
        self.assertNotIn(1, cache._cache)  # A retry alone would mask a vacant slot.
        self.assertEqual(cache.read(2, self.fail), OTHER)
        with self.paused_read(cache, fail=True):
            cache.invalidate(1)
            cache.read(1, lambda: NEW)
        self.assertEqual(cache.read(1, self.fail), NEW)
        self.assertEqual(cache.discarded, 0)
