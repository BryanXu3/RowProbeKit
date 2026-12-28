"""Exercise the file-backed visibility study in a fresh interpreter with Django."""

import json
import sys
import unittest
from collections import Counter
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from research.trigger_sets.visibility import run


class VisibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.statements = Counter()

        def count(execute, sql, params, many, context):
            cls.statements[sql.split()[0]] += 1
            return execute(sql, params, many, context)

        with run.connection.execute_wrapper(count):
            cls.study = run.measure()
        cls.rows = {(r["case"], r["query"], r["transaction"]): r for r in cls.study["rows"]}

    def test_django_statement_count_matches_the_sqlite_trace(self):
        self.assertEqual(self.statements["SELECT"], self.study["counts"]["candidate"]["selects"])
        # The raw SQL reference shares transaction control but bypasses the ORM.
        self.assertEqual(self.statements["BEGIN"], 24 + 54 + 72)
        self.assertEqual(set(self.statements), {"BEGIN", "SELECT"})

    def test_real_connections_keep_uncommitted_data_private_and_reset(self):
        with run.database() as (writer, reader):
            self.assertIsNot(writer, reader)
            file = Path(writer.execute("PRAGMA database_list").fetchone()[2])
            self.assertTrue(file.is_file())
            self.assertTrue(file.samefile(reader.execute("PRAGMA database_list").fetchone()[2]))
            self.assertEqual(reader.execute("PRAGMA journal_mode").fetchone(), ("wal",))
            self.assertEqual(reader.execute("PRAGMA query_only").fetchone(), (1,))
            writer.execute("BEGIN IMMEDIATE")
            writer.execute("INSERT INTO orders VALUES (2, 5700)")
            self.assertEqual(run.probe(writer), (2, 5700))
            self.assertEqual(run.probe(reader), (1, 4200))
            writer.rollback()
            self.assertEqual(run.probe(writer), (1, 4200))
        self.assertFalse(file.exists())
        self.assertIsNone(run.connection.connection)

    def test_a_read_before_the_commit_pins_the_snapshot(self):
        for primed in (False, True):
            with self.subTest(primed=primed), run.database() as (writer, reader):
                events = []
                writer.set_trace_callback(events.append)
                with run.transaction.atomic():
                    if primed:
                        self.assertEqual(run.probe(reader), (1, 4200))
                    run.commit_next(writer, 5700)
                    self.assertEqual(events[-1], "COMMIT")
                    self.assertEqual(run.probe(reader), (1, 4200) if primed else (2, 5700))
                self.assertEqual(run.probe(reader), (2, 5700))

    def test_every_condition_and_both_passes_are_counted(self):
        self.assertEqual(len(self.study["rows"]), 18)
        self.assertEqual(set(self.rows), set(product(run.CASES, run.QUERIES, run.BOUNDARIES)))
        self.assertEqual(self.study["cold_gates"], {"pass": 36, "review": 0, "fail": 0})
        self.assertEqual(
            self.study["counts"],
            {
                "reference": {
                    "sessions": 18,
                    "cold_sessions": 12,
                    "lookups": 24,
                    "selects": 24,
                    "update_commits": 8,
                },
                "candidate": {
                    "sessions": 108,
                    "cold_sessions": 72,
                    "lookups": 144,
                    "selects": 132,
                    "update_commits": 48,
                },
            },
        )
        self.assertEqual(json.loads(run.SNAPSHOT.read_bytes()), self.study)

    def test_object_reuse_and_snapshot_reuse_are_different(self):
        cached = self.rows["equal", "reuse", "call"]
        self.assertEqual(cached["selects"], [1, 0])
        self.assertTrue(cached["same_object"])
        self.assertEqual(cached["orders"], [1, 1])
        self.assertEqual(cached["reader"], 2)
        for mode in ("clone", "fresh"):
            held = self.rows["equal", mode, "session"]
            self.assertEqual(held["selects"], [1, 1])
            self.assertFalse(held["same_object"])
            self.assertEqual(held["orders"], [1, 1])
            self.assertEqual([held[k] for k in ("writer", "reader", "released")], [2, 1, 2])
            released = self.rows["equal", mode, "call"]
            self.assertEqual(released["selects"], [1, 1])
            self.assertEqual(released["orders"], [1, 2])
            self.assertEqual(released["gate"], "pass")

    def test_only_equal_amounts_can_hide_wrong_orders(self):
        for (case, query, boundary), row in self.rows.items():
            with self.subTest(case=case, query=query, boundary=boundary):
                update = case != "unchanged"
                stale = update and (query == "reuse" or boundary == "session")
                visible_error = stale and case == "different"
                self.assertEqual(row["commits"], int(update))
                self.assertEqual(row["orders"], [1, 2 if update and not stale else 1])
                self.assertEqual(row["reply"], "different" if visible_error else "match")
                self.assertEqual(row["origin"], "different" if stale else "match")
                self.assertEqual(row["reply_gate"], "fail" if visible_error else "pass")
                self.assertEqual(row["gate"], "fail" if stale else "pass")


if __name__ == "__main__":
    unittest.main()
