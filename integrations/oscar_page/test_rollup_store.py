"""Check the rollup observer and run the optional Oscar shop in a fresh process."""

import os
import sqlite3
import subprocess
import sys
import unittest
from collections import Counter
from contextlib import closing
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from integrations.oscar_page.rollup_store import _Reads, open_store


class RollupStoreTests(unittest.TestCase):
    def test_projection_precedes_fetch(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE order_line (order_id INTEGER, quantity INTEGER)")
            db.execute("INSERT INTO order_line VALUES (1, 4), (1, 4), (2, 3)")
            reads = _Reads({1: "first", 2: "second"})
            sql = 'SELECT SUM(quantity) AS units, order_id FROM "order_line" GROUP BY order_id ORDER BY order_id'
            cursor = reads(lambda query, params, *_: db.execute(query, params), sql, (), False, {})
            self.assertEqual(reads.line_columns, ("units", "order_id"))
            self.assertEqual(reads.line_rows, [])
            self.assertEqual(cursor.fetchone(), (8, 1))
            self.assertEqual(reads.line_rows, [("first", 8)])
            self.assertEqual(cursor.fetchall(), [(3, 2)])
            self.assertEqual(reads.line_rows, [("first", 8), ("second", 3)])

    @unittest.skipUnless(find_spec("django") and find_spec("oscar"), "Requires the Oscar integration")
    def test_rollup_history(self):
        root = Path(__file__).resolve().parents[2]
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                "from integrations.oscar_page.test_rollup_store import RollupStoreTests\n"
                "RollupStoreTests().exercise()",
            ],
            cwd=root,
            env={**os.environ, "PYTHONPATH": str(root / "src")},
            check=True,
            timeout=120,
        )

    def exercise(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        from .contents import verify_html
        from .fields import ItemTable

        bills = {
            buyer: [
                {"buyer": buyer, "order": f"{buyer}-{n}", "minute": n, "pence": 500 + n}
                for n in range(count, 0, -1)
            ]
            for buyer, count in (("long", 22), ("short", 2))
        }
        rows = (bills["long"] + bills["short"])[::-1]
        quantities = {row["order"]: [n, n, 1] if n % 2 else [n] for n, row in enumerate(rows, 2)}
        store = open_store(rows, quantities)
        self.assertEqual(store.page_size, 20)
        with connection.cursor() as cursor:
            self.assertEqual(cursor.execute("PRAGMA query_only").fetchone(), (1,))

        for buyer, number, pages in (("long", 1, 2), ("short", 1, 1), ("long", 2, 2)):
            client = store.client(buyer)
            start = (number - 1) * store.page_size
            expected = bills[buyer][start : start + store.page_size]
            aliases = tuple(row["order"] for row in expected)
            lean = store.page(client, number, method="lean")
            self.assertEqual(lean.line_columns, ("id", "order_id", "quantity"))
            self.assertEqual(
                Counter(lean.line_rows), Counter((k, n) for k in aliases for n in quantities[k])
            )
            for method in ("sum", "count", "history"):
                with CaptureQueriesContext(connection) as queries:
                    page = store.page(client, number, method=method)
                verify_html(page, expected, number, pages)
                self.assertEqual(page.delivered, aliases)
                self.assertEqual((page.selects, page.order_selects, page.count_selects), (13, 2, 1))
                self.assertEqual(page.line_selects, 1)
                self.assertEqual(page.line_columns, ("order_id", "units"))
                (sql,) = [q["sql"] for q in queries if ' FROM "order_line"' in q["sql"]]
                self.assertIn(" GROUP BY ", sql)
                self.assertIn(
                    'COUNT("order_line"."id")' if method == "count" else 'SUM("order_line"."quantity")', sql
                )
                calculate = len if method == "count" else sum
                scope = bills[buyer] if method == "history" else expected
                fetched = Counter((row["order"], calculate(quantities[row["order"]])) for row in scope)
                self.assertEqual(Counter(page.line_rows), fetched)
                self.assertTrue(all(type(n) is int for _, n in page.line_rows))
                table = ItemTable()
                table.feed(page.html)
                table.close()
                self.assertEqual(table.totals, [str(calculate(quantities[k])) for k in aliases])
                self.assertEqual(page.html == lean.html, method != "count")

                with patch.object(
                    connection, "execute_wrapper", side_effect=AssertionError("Unexpected trace")
                ):
                    plain = store.page(client, number, method=method, trace=False)
                self.assertTrue(plain.status == 200 and plain.html == page.html)
                self.assertEqual(
                    (plain.selects, plain.order_selects, plain.count_selects, plain.line_selects),
                    (0, 0, 0, 0),
                )
                self.assertEqual((plain.delivered, plain.line_columns, plain.line_rows), ((), (), ()))
        self.assertEqual(connection.execute_wrappers, [])
        self.assertIsNone(connection.connection.row_factory)


if __name__ == "__main__":
    unittest.main()
