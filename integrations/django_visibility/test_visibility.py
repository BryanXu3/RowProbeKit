"""Local Django/SQLite regressions. All tenant and price data here is synthetic."""

import json
import sys
import unittest
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from django.db import DatabaseError, connection, models, transaction

from integrations.django_visibility import check_visibility
from integrations.django_visibility.sample import example, fixture


class OrderTests(unittest.TestCase):
    def test_compatibility_import_uses_the_package(self):
        from rowprobekit.django_visibility import check_visibility as installed

        self.assertIs(check_visibility, installed)

    def test_compare_all_live_cases_to_the_independent_history_trial(self):
        counts = Counter()
        for row in fixture.measure()["rows"]:
            case, query, scope = row["case"], row["query"], row["transaction"]
            with self.subTest(case=case, query=query, scope=scope):
                result = example(query, scope, fixture.CASES[case])
                self.assertEqual(result["verdict"], row["gate"])
                self.assertEqual(result["origin"], row["origin"])
                self.assertEqual(result["reply"], row["reply"])
                self.assertEqual(result["selects"], row["selects"][1])
                self.assertEqual(result["probe_selects"], 1)
                self.assertEqual(result["corroboration"], "match")
                self.assertEqual(
                    result["reader"], "current" if row["writer"] == row["reader"] else "previous"
                )
                counts[result["finding"]] += 1
                if case == "unchanged" and query == "reuse":
                    self.assertEqual((result["selects"], result["finding"]), (0, "current"))
        self.assertEqual(counts, {"current": 10, "reader_behind": 6, "reuse_possible": 2})


class Rate(models.Model):
    company = models.TextField()
    sku = models.TextField()
    ref = models.TextField()
    cents = models.IntegerField()

    class Meta:
        app_label = "negotiated"
        db_table = "contract_rates"
        managed = False


ORG, SKU = "private-tenant", "private-item"
EXPECTED = ("private-current", 234567)


def quote(company):
    """A separate pricing function. Omitting the tenant filter can pick another contract."""
    rates = Rate.objects.filter(sku=SKU)
    if company is not None:
        rates = rates.filter(company=company)
    rate = rates.order_by("-id").first()
    return rate.ref, rate.cents


def probe():
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT ref, cents FROM contract_rates WHERE company=%s AND sku=%s ORDER BY id DESC LIMIT 1",
            [ORG, SKU],
        )
        return cursor.fetchone()


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.writer, self.reader = self.enterContext(fixture.database())
        self.writer.execute(
            "CREATE TABLE contract_rates (id INTEGER PRIMARY KEY, company TEXT, sku TEXT, ref TEXT, cents INT)"
        )
        insert = "INSERT INTO contract_rates VALUES (?, ?, ?, ?, ?)"
        self.writer.execute(insert, (1, ORG, SKU, "private-first", 123456))
        self.previous = quote(ORG)
        self.writer.executemany(
            insert, [(2, ORG, SKU, *EXPECTED), (3, "private-rival", SKU, "private-other", EXPECTED[1])]
        )
        self.committed = self.writer.execute("SELECT ref, cents FROM contract_rates WHERE id=2").fetchone()
        self.assertFalse(self.writer.in_transaction)

    def observe(self, **options):
        args = {
            "previous": self.previous,
            "expected": EXPECTED,
            "committed": self.committed,
            "lookup": lambda: quote(ORG),
            "probe": probe,
        }
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            result = check_visibility(connection, **(args | options))
        self.assertEqual(output.getvalue(), "")
        self.assertNotRegex(json.dumps(result), "private-|123456|234567|contract_rates|SELECT|RuntimeError")
        return result

    def test_manual_transaction_end_cannot_move_the_probe_to_a_new_snapshot(self):
        for callback in ("lookup", "selected", "fetched_keys", "corroborate", "probe"):
            for close in ("commit", "rollback"):
                with self.subTest(stage=callback, action=close):
                    self.writer.execute("UPDATE contract_rates SET cents=? WHERE id=2", (EXPECTED[1] - 1,))
                    connection.set_autocommit(False)
                    try:
                        with connection.cursor() as cursor:
                            cursor.execute("BEGIN")
                        prior = probe()
                        self.writer.execute("UPDATE contract_rates SET cents=? WHERE id=2", (EXPECTED[1],))
                        self.assertEqual(probe(), prior)

                        def stage(name, value, target=callback, end=close):
                            if name == target:
                                getattr(connection, end)()
                            return value

                        def lookup():
                            # Cached amount with a key read from the original snapshot.
                            key = Rate.objects.values_list("ref", flat=True).get(pk=2)
                            return stage("lookup", (key, EXPECTED[1]))

                        def independent():
                            stage("probe", None)
                            return probe()

                        result = self.observe(
                            previous=prior,
                            lookup=lookup,
                            selected=lambda: stage("selected", EXPECTED),
                            fetched_keys=lambda: stage("fetched_keys", (EXPECTED[0],)),
                            corroborate=lambda: stage("corroborate", 1),
                            probe=independent,
                        )
                        self.assertEqual(
                            (result["verdict"], result["finding"]), ("review", "reader_changed")
                        )
                        self.assertIsNone(result["probe_selects"])
                        self.assertFalse(self.reader.in_transaction)
                    finally:
                        connection.rollback()
                        connection.set_autocommit(True)

    def test_wrong_company_can_have_the_right_price(self):
        result = self.observe(lookup=lambda: quote(None))
        self.assertEqual(result["finding"], "wrong_origin")
        self.assertEqual(
            (result["verdict"], result["reply"], result["origin"]), ("fail", "match", "different")
        )

    def test_multiple_lookup_queries_exclude_the_probe(self):
        def lookup():
            if Rate.objects.filter(company=ORG).exists():
                return quote(ORG)
            return None

        result = self.observe(lookup=lookup, corroborate=lambda: 2)
        self.assertEqual((result["verdict"], result["selects"], result["probe_selects"]), ("pass", 2, 1))

    def test_changed_price_on_the_same_record_is_not_an_origin_error(self):
        self.writer.execute("UPDATE contract_rates SET cents=cents+1 WHERE id=2")
        committed = self.writer.execute("SELECT ref, cents FROM contract_rates WHERE id=2").fetchone()

        def stale_discount():
            key, amount = quote(ORG)
            return key, amount - 1

        result = self.observe(
            expected=(EXPECTED[0], EXPECTED[1] + 1),
            previous=EXPECTED,
            committed=committed,
            lookup=stale_discount,
        )
        self.assertEqual(
            (result["finding"], result["origin"], result["reply"]), ("wrong_reply", "match", "different")
        )

    def test_unconfirmed_or_inconsistent_commit_never_runs_a_callback(self):
        calls = []
        for evidence in (None, (None, 234567), self.previous, (EXPECTED[0], 123456)):
            result = self.observe(
                committed=evidence, lookup=lambda: calls.append(1), probe=lambda: calls.append(2)
            )
            self.assertEqual(result["verdict"], "review")
            self.assertIn(result["finding"], {"commit_unknown", "commit_conflict"})
        self.assertEqual(calls, [])

    def test_missing_origin_or_bad_types_cannot_pass_or_be_rendered(self):
        class Private:
            def __repr__(self):
                raise AssertionError("private-repr")

            __str__ = __repr__

        for source in (None, "", "  ", Private(), False):
            result = self.observe(lookup=lambda key=source: (key, EXPECTED[1]))
            self.assertEqual(
                (result["verdict"], result["origin"], result["reply"]), ("review", "unknown", "match")
            )
        self.assertEqual(self.observe(lookup=lambda: (EXPECTED[0], True))["reply"], "unknown")
        self.assertEqual(self.observe(previous=None)["finding"], "previous_unknown")
        self.assertEqual(self.observe(expected=Private())["finding"], "target_unknown")

    def test_unobserved_or_conflicting_probe_requires_review(self):
        for fn, why in (
            (lambda: EXPECTED, "probe_unverified"),
            (lambda: (probe(), probe())[0], "probe_unverified"),
            (lambda: (probe(), None)[1], "probe_unknown"),
            (lambda: quote(None), "reader_conflict"),
            (lambda: (probe(), self.previous)[1], "reader_conflict"),
        ):
            result = self.observe(probe=fn)
            self.assertEqual((result["verdict"], result["finding"]), ("review", why))

    def test_count_uncertainty_and_a_real_unwrapped_query(self):
        for count in (None, False, -1, "private-count", 2):
            result = self.observe(corroborate=lambda n=count: n)
            self.assertEqual(result["verdict"], "review")
            self.assertIn(result["finding"], {"query_unknown", "query_conflict"})
        selects = 0

        def count_sql(sql):
            nonlocal selects
            selects += sql.startswith("SELECT ")

        def bypass():
            return self.reader.execute("SELECT ref, cents FROM contract_rates WHERE id=2").fetchone()

        self.reader.set_trace_callback(count_sql)
        try:
            result = self.observe(lookup=bypass, corroborate=lambda: selects)
        finally:
            self.reader.set_trace_callback(None)
        self.assertEqual((selects, result["selects"], result["finding"]), (1, 0, "query_conflict"))

    def test_cte_is_unknown_instead_of_zero(self):
        def lookup():
            with connection.cursor() as cursor:
                cursor.execute(
                    "WITH r AS (SELECT * FROM contract_rates WHERE id=2) SELECT ref, cents FROM r"
                )
                return cursor.fetchone()

        result = self.observe(lookup=lookup)
        self.assertEqual(
            (result["verdict"], result["finding"], result["selects"]), ("review", "query_unknown", None)
        )

    def test_failures_are_redacted_and_never_retried(self):
        calls = []

        def broken():
            calls.append(1)
            raise RuntimeError("private-error contains SELECT and 234567")

        for name in ("lookup", "probe", "corroborate"):
            result = self.observe(**{name: broken})
            stage = "corroboration" if name == "corroborate" else name
            self.assertEqual((result["verdict"], result["finding"]), ("error", stage + "_error"))
        self.assertEqual(len(calls), 3)

        def swallowed():
            with connection.cursor() as cursor:
                try:
                    cursor.execute("SELECT * FROM private_absent_table")
                except DatabaseError:
                    return EXPECTED

        self.assertEqual(self.observe(lookup=swallowed)["finding"], "execution_error")

    def test_connection_boundaries_and_existing_observers_survive(self):
        statements = 0

        def outer(execute, sql, params, many, context):
            nonlocal statements
            statements += 1
            return execute(sql, params, many, context)

        with transaction.atomic(), connection.execute_wrapper(outer):
            wrappers = list(connection.execute_wrappers)
            start = self.writer.total_changes
            self.assertEqual(self.observe()["verdict"], "pass")
            self.assertIs(connection.connection, self.reader)
            self.assertTrue(connection.in_atomic_block and self.reader.in_transaction)
            self.assertEqual(connection.execute_wrappers, wrappers)
            self.assertEqual(self.writer.total_changes, start)
            self.assertEqual(statements, 2)

    def test_lost_reader_is_not_reopened_or_silently_replaced(self):
        def disconnected():
            value = quote(ORG)
            connection.close()
            return value

        self.assertEqual(self.observe(lookup=disconnected)["finding"], "reader_changed")
        self.assertIsNone(connection.connection)
        self.assertEqual(self.observe()["finding"], "reader_unopened")
        self.assertIsNone(connection.connection)

    def test_losing_the_connection_between_lookup_and_probe_never_reopens_it(self):
        def count_then_close():
            connection.close()
            return 1

        result = self.observe(corroborate=count_then_close)
        self.assertEqual((result["verdict"], result["finding"]), ("review", "reader_changed"))
        self.assertIsNone(result["probe_selects"])
        self.assertIsNone(connection.connection)

    def test_replacement_connection_cannot_supply_the_probe(self):
        def reconnect():
            connection.close()
            connection.ensure_connection()
            return 1

        result = self.observe(corroborate=reconnect)
        self.assertIsNot(connection.connection, self.reader)
        self.assertEqual((result["verdict"], result["finding"]), ("review", "reader_changed"))
        self.assertIsNone(result["probe_selects"])

    def test_closed_connection_can_keep_its_identity_until_atomic_exits(self):
        def close_during_observation():
            connection.close()
            return (EXPECTED[0],)

        with transaction.atomic():
            result = self.observe(fetched_keys=close_during_observation)
            self.assertIs(connection.connection, self.reader)
            self.assertTrue(connection.closed_in_transaction)
            self.assertEqual((result["verdict"], result["finding"]), ("review", "reader_changed"))
            self.assertIsNone(result["probe_selects"])
        self.assertIsNone(connection.connection)

    def test_observers_cannot_reconstruct_a_log_by_issuing_another_select(self):
        result = self.observe(fetched_keys=lambda: (quote(ORG)[0],))
        self.assertEqual((result["verdict"], result["finding"]), ("review", "observer_query"))
        self.assertIsNone(result["probe_selects"])

    def test_timeout_after_a_real_read_does_not_retry_or_expose_the_row(self):
        calls = []

        def interrupted():
            calls.append(quote(ORG))
            raise TimeoutError("private-" + calls[-1][0])

        result = self.observe(lookup=interrupted)
        self.assertEqual((result["verdict"], result["finding"]), ("error", "lookup_timeout"))
        self.assertEqual(calls, [EXPECTED])
        self.assertIsNone(result["probe_selects"])
        self.assertEqual(probe(), EXPECTED)

    def test_interrupted_sqlite_statement_is_an_execution_failure(self):
        self.reader.set_progress_handler(lambda: 1, 1)
        try:
            result = self.observe()
        finally:
            self.reader.set_progress_handler(None, 0)
        self.assertEqual((result["verdict"], result["finding"]), ("error", "lookup_error"))
        self.assertIsNone(result["probe_selects"])
        self.assertEqual(probe(), EXPECTED)


if __name__ == "__main__":
    unittest.main()
