"""在独立进程中对照 Oscar 客户列表、订单排名与实际 SQL 计数。"""

import os
import unittest
from unittest.mock import patch

from integrations.oscar_orders.shop import open_shop

ROWS = [
    {"buyer": "b0001", "order": "o00002", "minute": 0, "pence": 29},
    {"buyer": "b0002", "order": "o00003", "minute": 2, "pence": 12345678},
    {"buyer": "b0001", "order": "o00001", "minute": 1, "pence": 1},
] + [{"buyer": "b0003", "order": f"o{i:05}", "minute": i * 7 % 23, "pence": 13 * i} for i in range(4, 27)]


class ShopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, DJANGO_SETTINGS_MODULE="unused_external_settings"):
            cls.shop = open_shop(ROWS)
        cls.initial_counts = cls.shop.lookups, cls.shop.selects

    def setUp(self):
        self.shop.lookups = self.shop.selects = 0

    def test_only_fresh_in_memory_database(self):
        from django.db import connection

        self.assertEqual(self.initial_counts, (0, 0))
        self.assertGreater(self.shop.boot_seconds, 0)
        self.assertGreater(self.shop.migrate_seconds, 0)
        self.assertGreater(self.shop.load_seconds, 0)
        with connection.cursor() as cursor:
            databases = cursor.execute("PRAGMA database_list").fetchall()
            self.assertIn((0, "main", ""), databases)
            self.assertEqual({path for _, _, path in databases}, {""})
            self.assertEqual(cursor.execute("PRAGMA temp_store").fetchone(), (2,))
            self.assertEqual(cursor.execute("PRAGMA query_only").fetchone(), (1,))
        with self.assertRaises(RuntimeError):
            open_shop([])

    def test_rank_is_per_buyer_and_uses_placement_time(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(self.shop.lookup("b0001", 2), ("o00002", 29))
            self.assertEqual(self.shop.lookup("b0001", 1), ("o00001", 1))
            self.assertEqual(self.shop.lookup("b0002", 1), ("o00003", 12345678))
        self.assertEqual(len(queries), 3)
        self.assertIn("LIMIT 1 OFFSET 1", queries[0]["sql"])
        self.assertEqual((self.shop.lookups, self.shop.selects), (3, len(queries)))

    def test_misses_count_only_executed_selects(self):
        for buyer, rank in (("b0001", 0), ("b0001", -1), ("b0001", True), ("b9999", 1), ("b0001", 3)):
            with self.subTest(buyer=buyer, rank=rank), self.assertRaises(LookupError):
                self.shop.lookup(buyer, rank)
        self.assertEqual((self.shop.lookups, self.shop.selects), (5, 1))

    def test_unmodified_list_view_matches_ranks_across_pages(self):
        from django.contrib.auth import get_user_model
        from django.test import RequestFactory
        from oscar.apps.customer.views import OrderHistoryView

        customer = get_user_model().objects.get(username="b0003")
        self.assertTrue(customer.is_authenticated)
        view = OrderHistoryView.as_view()
        entries = []
        for page in (1, 2):
            request = RequestFactory().get("/accounts/orders/", {"page": page})
            request.user = customer
            response = view(request)
            self.assertEqual(response.status_code, 200)
            entries.extend((o.number, int(o.total_incl_tax * 100)) for o in response.context_data["orders"])
        self.assertEqual(len(entries), 23)
        self.assertEqual((self.shop.lookups, self.shop.selects), (0, 0))
        self.assertEqual(entries, [self.shop.lookup("b0003", rank) for rank in range(1, 24)])
        self.assertEqual((self.shop.lookups, self.shop.selects), (23, 23))


if __name__ == "__main__":
    unittest.main()
