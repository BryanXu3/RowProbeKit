"""Exercise real migrated Oscar tables, view dispatch, privacy and cost accounting."""

import sys
import unittest
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from integrations.oscar_visibility import run
from integrations.oscar_visibility.store import Reads, first_page, open_store, read_back


class OscarVisibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = cls.enterClassContext(open_store())
        cls.study = run.measure(cls.store)
        cls.rows = {(r["case"], r["mode"]): r for r in cls.study["rows"]}

    def test_distinct_connections_share_only_the_local_file(self):
        reader, writer = self.store.reader, self.store.writer
        self.assertIsNot(reader.connection, writer.connection)
        self.assertTrue(Path(reader.settings_dict["NAME"]).samefile(writer.settings_dict["NAME"]))
        for db, restricted in ((reader, 1), (writer, 0)):
            self.assertTrue(db.get_autocommit())
            self.assertFalse(db.in_atomic_block)
            with db.cursor() as cursor:
                self.assertEqual(cursor.execute("PRAGMA journal_mode").fetchone(), ("wal",))
                self.assertEqual(cursor.execute("PRAGMA query_only").fetchone(), (restricted,))

    def test_a_newer_same_price_order_for_another_buyer_stays_out(self):
        from oscar.apps.order.models import Order

        buyer, prior, later = self.store.seed(7912)
        self.store.publish(later)
        other = Order.objects.using("writer").filter(date_placed__gt=later.date_placed).latest("pk")
        self.assertNotEqual(other.user_id, buyer.pk)
        self.assertEqual(other.total_incl_tax, later.total_incl_tax)
        reads = Reads()
        with reads.watch(self.store.reader):
            page = list(first_page(buyer))
        self.assertEqual(reads.delivered, [(buyer.pk, later.number), (buyer.pk, prior[0])])
        self.assertEqual([order.number for order in page], [later.number, prior[0]])
        self.assertEqual(read_back(self.store.reader, buyer), (later.number, 7912))
        self.assertEqual((reads.selects, reads.counts), (2, 1))

    def test_upstream_get_sees_updates_and_held_transaction_keeps_the_old_snapshot(self):
        for case in ("equal", "different"):
            current, held = self.rows[case, "native"], self.rows[case, "held"]
            self.assertEqual((current["verdict"], current["returned"]), ("pass", "new"))
            self.assertEqual((held["verdict"], held["finding"]), ("fail", "reader_behind"))
            self.assertEqual((held["returned"], held["released"]), ("prior", "new"))
            self.assertEqual((current["page_rows"], held["page_rows"]), ([1, 2], [1, 1]))
            for row in (current, held):
                self.assertEqual((row["first_selects"], row["selects"]), (2, 2))
                self.assertEqual(row["order_counts"], [1, 1])
                self.assertEqual(row["corroboration"], "match")
                self.assertFalse(row["same_object"])

    def test_a_count_is_not_a_page_refresh(self):
        for case in ("equal", "different"):
            cached, counted = self.rows[case, "reuse"], self.rows[case, "reuse_count"]
            self.assertEqual((cached["selects"], cached["finding"]), (0, "reuse_possible"))
            self.assertEqual((counted["selects"], counted["finding"]), (1, "wrong_origin"))
            self.assertEqual(counted["order_counts"], [1, 1])
            for row in (cached, counted):
                self.assertTrue(row["same_object"])
                self.assertEqual(row["page_rows"], [1, 0])
                self.assertEqual(row["reader"], "current")
                self.assertEqual(row["origin"], "different")
                self.assertEqual(row["reply"], "match" if case == "equal" else "different")

    def test_observer_requires_known_queries_complete_delivery_and_the_intended_buyer(self):
        buyer, _, _ = self.store.seed(None)
        reads = Reads()
        self.assertIsNone(reads.order_keys(buyer.pk))
        with reads.watch(self.store.reader):
            orders = list(first_page(buyer))
            self.assertIsNone(reads.order_keys(buyer.pk))
        self.assertEqual(reads.order_keys(buyer.pk), (orders[0].number,))
        self.assertIsNone(reads.order_keys(buyer.pk + 1))
        other = Reads()
        with other.watch(self.store.reader), self.store.reader.cursor() as cursor:
            cursor.execute("SELECT 1").fetchone()
        self.assertIsNone(other.order_keys(buyer.pk))
        partial = Reads()
        with partial.watch(self.store.reader), self.store.reader.cursor() as cursor:
            cursor.execute('SELECT number FROM "order_order" LIMIT 1').fetchone()
        self.assertIsNone(partial.order_keys(buyer.pk))

    def test_complete_delivery_log_only_changes_the_two_stale_count_findings(self):
        study = run.measure(self.store, with_rows=True)
        paired = run.compare_rows(self.study, study)
        self.assertEqual(run.encode(paired).encode(), run.ROW_EVIDENCE.read_bytes())
        self.assertEqual(paired["changed"], 2)
        for row in paired["rows"]:
            if row["mode"] == "reuse_count" and row["case"] != "unchanged":
                self.assertEqual((row["selects"], row["fetched_rows"]), (1, 0))
                self.assertEqual(
                    (row["without_rows"], row["with_rows"]), ("wrong_origin", "reuse_possible")
                )
            else:
                self.assertEqual(row["without_rows"], row["with_rows"])
            if row["mode"] == "missing_origin":
                self.assertGreater(row["fetched_rows"], 0)
                self.assertEqual((row["verdict"], row["with_rows"]), ("review", "lookup_unknown"))

    def test_missing_origin_is_inconclusive_even_when_the_fixture_knows_the_order(self):
        for case in run.CASES:
            row = self.rows[case, "missing_origin"]
            self.assertEqual(row["returned"], row["released"])
            self.assertEqual((row["verdict"], row["finding"]), ("review", "lookup_unknown"))
            self.assertEqual((row["reply"], row["origin"]), ("match", "unknown"))
            self.assertIsNone(row["probe_selects"])
        for mode in ("native", "held", "reuse", "reuse_count"):
            row = self.rows["unchanged", mode]
            self.assertEqual((row["updates"], row["verdict"]), (0, "pass"))

    def test_costs_and_redaction_repeat_without_database_identifiers(self):
        self.assertEqual(set(self.rows), set(product(run.CASES, run.MODES)))
        self.assertEqual(self.study["verdicts"], {"pass": 6, "fail": 6, "review": 3})
        self.assertEqual(
            self.study["counts"],
            {
                "sessions": 30,
                "updates": 20,
                "first_selects": 60,
                "selects": 42,
                "probe_selects": 24,
                "writer_selects": 30,
                "released_selects": 30,
            },
        )
        text = run.encode(self.study)
        self.assertEqual(text.encode(), run.SNAPSHOT.read_bytes())
        for private in (
            self.store.reader.settings_dict["NAME"],
            "fixture-",
            "unit-",
            "GBP",
            "SELECT ",
            "4200",
            "5700",
        ):
            self.assertNotIn(private, text)
        self.assertEqual(run.run_case(self.store, "equal", "held"), self.rows["equal", "held"])


if __name__ == "__main__":
    unittest.main()
