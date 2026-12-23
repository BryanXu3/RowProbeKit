"""Exercise the Oscar observer with a disposable, read-only SQLite fixture."""

import sqlite3
import unittest

from integrations.oscar_reads.monitor import watch

KNOWN = frozenset({"A", "B", "1"})


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.raw = sqlite3.connect(":memory:")
        self.addCleanup(self.raw.close)
        self.raw.execute("PRAGMA query_only=ON")

    def assert_restored(self):
        self.assertIsNone(self.raw.row_factory)
        self.assertIs(self.raw.text_factory, str)

    def test_deliveries_keep_order_duplicates_and_tuple_values(self):
        with watch(self.raw, KNOWN) as read:
            cursor = self.raw.execute("SELECT 25, 'B' AS NuMbEr UNION ALL SELECT 42, 'A'")
            self.assertEqual(read.rows, [])
            self.assertEqual(cursor.fetchone(), (25, "B"))
            self.assertEqual(read.rows, ["B"])
            self.assertEqual(cursor.fetchall(), [(42, "A")])
            self.assertEqual(list(self.raw.execute("SELECT 'B' AS number")), [("B",)])
        self.assertEqual(read.rows, ["B", "A", "B"])
        self.assertTrue(read.complete)
        self.assert_restored()

    def test_empty_result(self):
        with watch(self.raw, KNOWN) as read:
            self.assertIsNone(self.raw.execute("SELECT 'A' AS number WHERE 0").fetchone())
        self.assertEqual(read.rows, [])
        self.assertTrue(read.complete)

    def test_unknown_rows_still_count(self):
        with watch(self.raw, KNOWN) as read:
            for value in ("outside", "a", "A ", None, 1, b"A"):
                self.raw.execute("SELECT ? AS number", (value,)).fetchall()
            self.raw.execute("SELECT 'A' AS id").fetchall()
            self.raw.execute("SELECT 'A' AS number, 'A' AS NUMBER").fetchall()
            self.raw.execute("SELECT 'A' AS ｎｕｍｂｅｒ").fetchall()
        self.assertEqual(read.rows, [None] * 9)
        self.assertTrue(read.complete)

    def test_replaced_factory_cannot_certify_zero(self):
        with watch(self.raw, KNOWN) as read:
            self.raw.row_factory = None
            self.raw.execute("SELECT 'A' AS number").fetchall()
        self.assertEqual(read.rows, [])
        self.assertFalse(read.complete)
        self.assert_restored()

    def test_old_factory_still_delivers_when_connection_changes(self):
        with watch(self.raw, KNOWN) as read:
            cursor = self.raw.cursor()
            self.raw.row_factory = None
            cursor.execute("SELECT 'B' AS number").fetchall()
            self.raw.row_factory = cursor.row_factory
        self.assertEqual(read.rows, ["B"])
        self.assertFalse(read.complete)

    def test_rewritten_text_cannot_invent_a_match(self):
        with watch(self.raw, KNOWN) as read:
            self.raw.text_factory = lambda _: "A"
            self.assertEqual(self.raw.execute("SELECT 'outside' AS number").fetchone(), ("A",))
            self.raw.text_factory = str
        self.assertEqual(read.rows, [None])
        self.assertFalse(read.complete)

    def test_exception_propagates_and_restores_both_factories(self):
        with self.assertRaisesRegex(RuntimeError, "interrupted"), watch(self.raw, KNOWN) as read:
            self.raw.execute("SELECT 'B' AS number").fetchall()
            self.raw.row_factory = sqlite3.Row
            self.raw.text_factory = bytes
            raise RuntimeError("interrupted")
        self.assertEqual(read.rows, ["B"])
        self.assertFalse(read.complete)
        self.assert_restored()

    def test_query_error_is_not_a_complete_empty_read(self):
        with self.assertRaises(sqlite3.OperationalError), watch(self.raw, KNOWN) as read:
            self.raw.execute("SELECT number FROM missing_table")
        self.assertFalse(read.complete)
        self.assert_restored()

    def test_refuses_nondefault_factories_without_disturbing_them(self):
        for row, text in ((sqlite3.Row, str), (None, bytes)):
            self.raw.row_factory, self.raw.text_factory = row, text
            with self.assertRaises(ValueError), watch(self.raw, KNOWN):
                self.fail("Expected rejection on entry")
            self.assertIs(self.raw.row_factory, row)
            self.assertIs(self.raw.text_factory, text)

    def test_limit_is_per_scope_and_overflow_stays_incomplete_if_caught(self):
        with watch(self.raw, KNOWN) as read:
            for _ in range(256):
                self.raw.execute("SELECT 'A' AS number").fetchall()
            self.assertTrue(read.complete)
            with self.assertRaises(OverflowError):
                self.raw.execute("SELECT 'B' AS number").fetchall()
        self.assertEqual(read.rows, ["A"] * 256)
        self.assertFalse(read.complete)
        self.assert_restored()
        with watch(self.raw, KNOWN) as fresh:
            self.raw.execute("SELECT 'B' AS number").fetchall()
        self.assertEqual(fresh.rows, ["B"])
        self.assertTrue(fresh.complete)
