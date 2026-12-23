"""Exercise real Oscar transactions in a child process, keeping test discovery Django-free."""

import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from importlib.util import find_spec
from pathlib import Path
from threading import get_ident

from integrations.oscar_commits.database import open_ledger


class DatabaseTests(unittest.TestCase):
    def test_invalid_windows_fail_before_django_setup(self):
        for bad in (None, [], [(1, 2)], [[True, 1, 2]], [[0, 3, 4]], [[1, -2, 3]], [[1, 2, 10**12]]):
            with self.subTest(entries=bad), self.assertRaises(ValueError):
                open_ledger(bad)

    @unittest.skipUnless(find_spec("django") and find_spec("oscar"), "Requires the Oscar integration")
    def test_commits_and_reads(self):
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                "from integrations.oscar_commits.test_database import DatabaseTests\n"
                "DatabaseTests().exercise_ledger()",
            ],
            cwd=Path(__file__).resolve().parents[2],
            check=True,
            timeout=120,
        )

    def exercise_ledger(self):
        from django.db import OperationalError, connection

        entries = [[5, 100, 150]] + [(1, 200, 200)] * 9999
        ledger = open_ledger(entries)
        entries[0][2] = 999
        with self.assertRaises(RuntimeError):
            open_ledger(entries)
        self.assertIsNone(ledger.worker_id)
        self.assertEqual((ledger.count(), ledger.selects, ledger.inserts), (10000, 0, 0))
        with self.assertRaises(RuntimeError):
            ledger.latest(1)
        for bad in (True, 0, -1, 10001):
            with self.assertRaises(ValueError):
                ledger.place(bad, lambda: None)

        notices = []
        writes = []

        def record(execute, sql, params, many, context):
            result = execute(sql, params, many, context)
            if sql.startswith('INSERT INTO "order_order"'):
                writes.append(connection.in_atomic_block)
            return result

        def check_reader():
            with connection.cursor() as cursor, self.assertRaises(OperationalError):
                cursor.execute('UPDATE "order_order" SET number=number WHERE 0')
            with self.assertRaises(RuntimeError):
                ledger.place(1, lambda: None)
            with self.assertRaises(RuntimeError):
                ledger.count()

        with ThreadPoolExecutor(max_workers=1) as pool, connection.execute_wrapper(record):

            def read(index):
                return pool.submit(ledger.latest, index).result(timeout=10)

            def notify():
                notices.append((get_ident(), connection.in_atomic_block, ledger.count(), read(1)))

            self.assertEqual(read(1), ("h0001-prev", 100))
            self.assertEqual(read(10000), ("h10000-prev", 200))
            self.assertNotEqual(ledger.worker_id, get_ident())
            self.assertEqual(ledger.worker_id, pool.submit(get_ident).result())
            pool.submit(check_reader).result()
            with ThreadPoolExecutor(max_workers=1) as other, self.assertRaises(RuntimeError):
                other.submit(ledger.latest, 1).result()

            ledger.place(1, notify, rollback=True)
            self.assertEqual((notices, writes, ledger.count()), ([], [True], 10000))
            self.assertEqual(read(1), ("h0001-prev", 100))
            ledger.place(1, notify)
            self.assertEqual(notices, [(get_ident(), False, 10001, ("h0001-last", 150))])
            with self.assertRaises(ValueError):
                ledger.place(1, notify)
            self.assertEqual(read(10000), ("h10000-prev", 200))
            ledger.place(10000, lambda: None)
            self.assertEqual(read(10000), ("h10000-last", 200))
            self.assertEqual((ledger.inserts, ledger.selects, ledger.count()), (3, 6, 10002))
            self.assertEqual(writes, [True, True, True])


if __name__ == "__main__":
    unittest.main()
