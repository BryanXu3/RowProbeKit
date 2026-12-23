"""Check support replies against Oscar's SQL and the calls made to a real LRU cache."""

import unittest
from unittest.mock import MagicMock, call

from cachetools import LRUCache
from django.db import connection
from django.test.utils import CaptureQueriesContext

from integrations.oscar_orders.shop import open_shop
from integrations.oscar_reads.endpoint import MODES, make

ROWS = [
    {"buyer": "a", "order": "a-old", "minute": 2, "pence": 200},
    {"buyer": "a", "order": "a-new", "minute": 8, "pence": 729},
    {"buyer": "b", "order": "b-new", "minute": 9, "pence": 1301},
    {"buyer": "a", "order": "a-mid", "minute": 5, "pence": 500},
]


class EndpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shop = open_shop(ROWS)

    def setUp(self):
        lru = LRUCache(maxsize=4)
        self.cache = MagicMock(spec_set=["__getitem__", "__setitem__"])
        self.cache.__getitem__.side_effect = lru.__getitem__
        self.cache.__setitem__.side_effect = lru.__setitem__

    def read(self, handle, buyer, ticket, *, scope="full", limit=1, amount_only=False):
        with CaptureQueriesContext(connection) as queries:
            result = handle({"buyer": buyer, "ticket": ticket, "scope": scope})
        self.assertEqual(len(queries), int(limit > 0))
        if limit:
            fields = ["total_incl_tax"] if amount_only else ["number", "total_incl_tax"]
            columns = ", ".join(f'"order_order"."{name}" AS "{name}"' for name in fields)
            self.assertEqual(
                queries[0]["sql"],
                f'SELECT {columns} FROM "order_order" WHERE "order_order"."user_id" = '
                f'{self.shop._users[buyer].pk} ORDER BY "order_order"."date_placed" DESC LIMIT {limit}',
            )
        return result

    def test_direct_reads_use_the_latest_order_and_ignore_the_ticket(self):
        for mode in ("exact", "wide", "late", "amount"):
            with self.subTest(mode=mode):
                handle = make(mode, self.shop, self.cache)
                options = {"limit": 2 if mode == "wide" else 1, "amount_only": mode == "amount"}
                for buyer, total in (("a", 729), ("b", 1301)):
                    label = None if mode == "amount" else buyer + "-new"
                    self.assertEqual(self.read(handle, buyer, "a-old", **options), ("ok", total, label))
        self.assertEqual(self.cache.mock_calls, [])

    def test_only_late_selects_an_order_before_denial(self):
        for mode in MODES:
            with self.subTest(mode=mode):
                handle = make(mode, self.shop, self.cache)
                reply = self.read(handle, "a", "a-new", scope="blocked", limit=int(mode == "late"))
                self.assertEqual(reply, ("denied", None, None))
                self.assertEqual(self.cache.mock_calls, [])

    def test_split_stores_real_orders_per_buyer_but_displays_the_ticket(self):
        handle = make("split", self.shop, self.cache)
        self.assertEqual(self.read(handle, "a", "a-old"), ("ok", 729, "a-old"))
        self.assertEqual(self.read(handle, "b", None), ("ok", 1301, None))
        self.assertEqual(self.read(handle, "a", "a-new", limit=0), ("ok", 729, "a-new"))
        self.assertEqual(
            self.cache.mock_calls,
            [
                call.__getitem__(("a", 1)),
                call.__setitem__(("a", 1), ("a-new", 729)),
                call.__getitem__(("b", 1)),
                call.__setitem__(("b", 1), ("b-new", 1301)),
                call.__getitem__(("a", 1)),
            ],
        )

    def test_mixed_reuses_the_first_amount_under_the_second_buyers_ticket(self):
        handle = make("mixed", self.shop, self.cache)
        self.assertEqual(self.read(handle, "a", None), ("ok", 729, None))
        self.assertEqual(self.read(handle, "b", "b-new", limit=0), ("ok", 729, "b-new"))
        self.assertEqual(
            self.cache.mock_calls,
            [call.__getitem__(1), call.__setitem__(1, ("a-new", 729)), call.__getitem__(1)],
        )

    def test_reject_unknown_mode(self):
        with self.assertRaises(ValueError):
            make("unknown", self.shop, self.cache)


if __name__ == "__main__":
    unittest.main()
