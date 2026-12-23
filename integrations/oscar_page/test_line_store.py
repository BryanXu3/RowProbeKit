"""Exercise the optional Oscar integration in its own Python process."""

import os
import re
import subprocess
import sys
import unittest
from collections import Counter
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from integrations.oscar_page.line_store import ROUTES, open_store


class LineStoreTests(unittest.TestCase):
    def test_quantities_required_per_order(self):
        for quantities in ({}, {"a": []}, {"a": [True]}, {"a": [0]}, {"a": [-1]}, {"a": [1], "b": [1]}):
            with self.assertRaises(ValueError):
                open_store([{"order": "a"}], quantities)

    @unittest.skipUnless(find_spec("django") and find_spec("oscar"), "Requires the Oscar integration")
    def test_line_history(self):
        root = Path(__file__).resolve().parents[2]
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                "from integrations.oscar_page.test_line_store import LineStoreTests\nLineStoreTests().exercise()",
            ],
            cwd=root,
            env={**os.environ, "PYTHONPATH": str(root / "src")},
            check=True,
            timeout=120,
        )

    def exercise(self):
        from django.db import connection
        from django.urls import resolve, reverse

        from .contents import verify_html

        bills = {
            buyer: [
                {"buyer": buyer, "order": f"{buyer}-{n}", "minute": n, "pence": 100_000 + 17 * n}
                for n in range(count, 0, -1)
            ]
            for buyer, count in (("short", 3), ("long", 22))
        }
        rows = (bills["short"] + bills["long"])[::-1]
        quantities = {x["order"]: [i, i] if i % 2 else [i] for i, x in enumerate(rows, 1)}
        store = open_store(rows, quantities)
        from oscar.apps.customer.views import OrderHistoryView
        from oscar.apps.order.models import Line

        self.assertEqual(store.page_size, 20)
        self.assertIs(resolve(reverse(ROUTES["original"])).func.view_class, OrderHistoryView)
        full = tuple(field.column for field in Line._meta.concrete_fields)
        self.assertEqual(len(full), 22)
        with connection.cursor() as cursor:
            self.assertEqual({path for _, _, path in cursor.execute("PRAGMA database_list")}, {""})
            self.assertEqual(cursor.execute("PRAGMA query_only").fetchone(), (1,))

        for buyer, number, pages in (("short", 1, 1), ("long", 1, 2), ("long", 2, 2)):
            start = (number - 1) * store.page_size
            expected = bills[buyer][start : start + store.page_size]
            aliases = tuple(row["order"] for row in expected)
            units = [str(sum(quantities[alias])) for alias in aliases]
            lines = Counter((alias, n) for alias in aliases for n in quantities[alias])
            for method in ("original", "batched", "lean"):
                page = store.page(store.client(buyer), number, method=method)
                verify_html(page, expected, number, pages)
                self.assertEqual(re.findall(r"<td>([0-9]+)</td>", page.html), units)
                self.assertEqual(page.delivered, aliases)
                self.assertEqual(Counter(page.line_rows), lines)
                columns = ("id", "order_id", "quantity") if method == "lean" else full
                self.assertEqual(page.line_columns, columns)
                queries = len(aliases) if method == "original" else 1
                self.assertEqual((page.selects, page.line_selects), (12 + queries, queries))
                self.assertEqual((page.order_selects, page.count_selects), (2, 1))
                if method == "original":
                    original = page.html
                else:
                    self.assertTrue(original == page.html)

        with patch.object(connection, "execute_wrapper", side_effect=AssertionError("Unexpected observer")):
            plain = store.page(store.client("long"), 2, method="lean", trace=False)
        self.assertTrue(plain.status == 200 and plain.html == original)
        self.assertEqual(
            (plain.selects, plain.order_selects, plain.count_selects, plain.line_selects), (0, 0, 0, 0)
        )
        self.assertEqual((plain.delivered, plain.line_columns, plain.line_rows), ((), (), ()))
        self.assertEqual(connection.execute_wrappers, [])
        self.assertIsNone(connection.connection.row_factory)


if __name__ == "__main__":
    unittest.main()
