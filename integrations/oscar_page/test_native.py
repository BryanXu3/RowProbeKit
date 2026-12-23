"""Keep test discovery and the calling process independent of Django settings."""

import os
import subprocess
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from integrations.oscar_page.native import _Reads, open_store


class NativeTests(unittest.TestCase):
    @unittest.skipUnless(find_spec("django") and find_spec("oscar"), "Requires the Oscar integration")
    def test_native_history(self):
        root = Path(__file__).resolve().parents[2]
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                "from integrations.oscar_page.test_native import NativeTests\nNativeTests().exercise()",
            ],
            cwd=root,
            env={**os.environ, "PYTHONPATH": str(root / "src")},
            check=True,
            timeout=120,
        )

    def exercise(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from django.urls import reverse

        from integrations.oscar_orders.business import Sample

        sample = Sample()
        store = open_store(sample.rows[::-1])
        from oscar.apps.customer.views import OrderHistoryView

        self.assertEqual(store.page_size, OrderHistoryView.paginate_by)
        self.assertEqual(store.page_size, 20)
        with connection.cursor() as cursor:
            self.assertEqual({path for _, _, path in cursor.execute("PRAGMA database_list")}, {""})
            self.assertEqual(cursor.execute("PRAGMA temp_store").fetchone(), (2,))
            self.assertEqual(cursor.execute("PRAGMA query_only").fetchone(), (1,))

        buyers = sorted(sample.bills, key=lambda buyer: len(sample.bills[buyer]))
        a, b = buyers[-1], buyers[0]
        first, second = store.client(a), store.client(b)
        response = first.get(reverse("customer:order-list"))
        self.assertEqual(response.wsgi_request.path, "/accounts/orders/")
        self.assertEqual(response.wsgi_request.user.username, a)
        self.assertIs(response.resolver_match.func.view_class, OrderHistoryView)
        self.assertTrue(response.is_rendered)
        self.assertIn("oscar/customer/order/order_list.html", response.template_name)

        for buyer, client, page in ((a, first, 1), (b, second, 1), (a, first, 2)):
            start = (page - 1) * store.page_size
            rows = sample.bills[buyer][start : start + store.page_size]
            with CaptureQueriesContext(connection) as queries:
                result = store.page(client, page)
            self.assertEqual(result.status, 200)
            self.assertEqual(result.delivered, tuple(row["order"] for row in rows))
            self.assertTrue(all(f"/accounts/orders/{row['order']}/" in result.html for row in rows))
            self.assertTrue("£" in result.html and "Order history" in result.html)
            sql = [q["sql"] for q in queries if q["sql"].startswith("SELECT ")]
            self.assertEqual(result.selects, len(sql))
            self.assertEqual(
                (result.order_selects, result.count_selects, result.line_selects), (2, 1, len(rows))
            )
            self.assertTrue(any('FROM "order_order"' in query and "COUNT(" in query for query in sql))
            if page == 2:
                self.assertTrue(
                    any('FROM "order_order"' in query and "OFFSET 20" in query for query in sql)
                )
            with patch.object(_Reads, "__call__", side_effect=AssertionError("Unexpected observer")):
                plain = store.page(client, page, trace=False)
            self.assertTrue(plain.status == 200 and plain.html == result.html)
            self.assertEqual((plain.selects, plain.order_selects, plain.delivered), (0, 0, ()))
        self.assertIsNone(connection.connection.row_factory)
        self.assertEqual(connection.execute_wrappers, [])


if __name__ == "__main__":
    unittest.main()
