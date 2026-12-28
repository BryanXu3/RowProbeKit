"""Live template tests. Use a fresh process with the project's pinned Oscar environment."""

import sys
import unittest
from copy import copy
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from integrations.oscar_page.amounts import run


class NativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client, cls.ledger = run.open_fixture()
        cls.data = run.measure(cls.client, cls.ledger)
        cls.rows = {(r["page"], r["mode"]): r for r in cls.data["rows"]}

    def capture(self):
        from django.db import connection
        from django.urls import reverse

        from integrations.oscar_page.amounts.observer import observe
        from integrations.oscar_page.native import _Reads

        reads = _Reads()
        with connection.execute_wrapper(reads), observe() as events:
            response = self.client.get(reverse("customer:order-list"), {"page": 2})
        return response, run.table_of(response), tuple(reads.delivered), events

    def test_real_template_identity_and_per_page_sources(self):
        from django.template.loader import get_template
        from oscar.apps.customer.views import OrderHistoryView

        from integrations.oscar_page.amounts import observer

        response, table, receipt, events = self.capture()
        self.assertIs(response.resolver_match.func.view_class, OrderHistoryView)
        self.assertEqual(Path(get_template(observer.NAME).origin.name).resolve(), observer.INSTALLED)
        self.assertTrue(response.is_rendered)
        self.assertEqual(receipt, tuple(row["order"] for row in self.ledger[20:]))
        self.assertEqual(table.lines, run.visible_rows(self.ledger, 2))
        rows = response.context_data["orders"]._result_cache
        for slot, row in enumerate(rows):
            event = events.cells[slot, "amount"][0]
            self.assertIs(events.loaded[slot][0], row)
            self.assertIs(event.objects[0], row)
            self.assertIs(event.objects[1], row)
            self.assertIs(event.calls[0][0], row.total_incl_tax)
        self.assertEqual(rows[0].total_incl_tax, rows[1].total_incl_tax)
        self.assertIsNot(rows[0].total_incl_tax, rows[1].total_incl_tax)

    def test_only_source_exchange_leaves_both_visible_rows_unchanged(self):
        for page, count in ((1, 20), (2, 2)):
            normal = self.rows[page, "native"]
            self.assertEqual(normal["source_slots"], list(range(1, count + 1)))
            self.assertEqual(normal["counts"], {"pass": count})
            swapped = self.rows[page, "exchange"]
            reordered = self.rows[page, "reorder"]
            for row in (swapped, reordered):
                self.assertEqual(row["source_slots"][:2], [2, 1])
                self.assertEqual(row["counts"]["fail"], 2)
            self.assertTrue(swapped["visible_match"])
            self.assertFalse(reordered["visible_match"])
            self.assertEqual(swapped["issues"], {"wrong_source": 2})
            self.assertEqual(reordered["issues"], {"row_order": 2})
        self.assertFalse(self.rows[1, "different"]["visible_match"])
        self.assertEqual(self.rows[1, "different"]["source_slots"][0], 3)

    def test_unknown_is_local_unless_the_whole_receipt_is_missing(self):
        for page in (1, 2):
            for mode, why in (
                ("detached", "unbound_object"),
                ("input_only", "filter_input"),
                ("missing_event", "event_count"),
            ):
                row = self.rows[page, mode]
                self.assertEqual(row["issues"], {why: 1})
                self.assertIsNone(row["source_slots"][0])
                self.assertEqual(row["counts"]["pass"], row["rows"] - 1)
            missing = self.rows[page, "missing_receipt"]
            self.assertEqual(missing["counts"], {"unknown": missing["rows"]})

    def test_stale_events_wrong_page_duplicate_callbacks_and_edited_output(self):
        response, table, receipt, events = self.capture()

        def assess(trace):
            return run.assess(response, table, 2, self.ledger, receipt, trace)

        for bad in (None, self.capture()[3], replace(events, loaded=events.loaded[:1])):
            self.assertEqual(assess(bad), [("unknown", "materialization", None)] * 2)
        duplicate = replace(events, cells={**events.cells, (0, "amount"): events.cells[0, "amount"] * 2})
        self.assertEqual(assess(duplicate)[0], ("unknown", "event_count", None))
        wrong = run.assess(response, table, 1, self.ledger, receipt, events)
        self.assertEqual(wrong, [("unknown", "pagination", None)] * 20)
        table.lines[0] = (table.lines[0][0], "changed")
        self.assertEqual(assess(events)[0], ("unknown", "output_conflict", None))

    def test_replacing_the_cached_model_or_its_total_does_not_rebind_the_source(self):
        from django.template.defaulttags import ForNode

        from integrations.oscar_page.amounts import observer

        render = ForNode.render

        def substitute(node, context):
            if observer.native(node) and node.sequence.token == "orders":
                cache = context["orders"]._result_cache
                if change == "model":
                    cache[0] = copy(cache[0])
                else:
                    cache[0].total_incl_tax, cache[1].total_incl_tax = (
                        cache[1].total_incl_tax,
                        cache[0].total_incl_tax,
                    )
            return render(node, context)

        for change in ("model", "field"):
            with self.subTest(change=change), patch.object(ForNode, "render", substitute):
                row = run.condition(self.client, self.ledger, 2, "native")
            self.assertTrue(row["visible_match"])
            self.assertEqual(row["issues"], {"materialization": 2})
            self.assertEqual(row["source_slots"], [None, None])

    def test_no_extra_sql_against_independent_sqlite_counter(self):
        from django.db import connection

        for page in (1, 2):
            for instrument in (False, True):
                count = 0

                def tally(statement):
                    nonlocal count
                    count += statement.lstrip().upper().startswith("SELECT ")

                connection.connection.set_trace_callback(tally)
                try:
                    _, reads, _ = run.request(self.client, self.ledger, page, "native", instrument)
                finally:
                    connection.connection.set_trace_callback(None)
                self.assertEqual(count, reads.selects)
                self.assertEqual(count, 32 if page == 1 else 14)
                self.assertEqual((reads.count_selects, reads.order_selects), (1, 2))
        self.assertFalse(connection.execute_wrappers)

    def test_context_and_compiled_filter_restored_after_exception(self):
        from django.template import Context
        from django.template.base import Variable, VariableNode
        from django.template.context import BaseContext
        from django.template.loader import get_template

        from integrations.oscar_page.amounts import observer
        from integrations.oscar_page.amounts.controls import inject

        template = get_template(observer.NAME).template
        nodes = template.nodelist.get_nodes_by_type(VariableNode)
        (target,) = [node for node in nodes if observer.kind(node) == "amount"]
        filters = target.filter_expression.filters
        before = VariableNode.render, BaseContext.__getitem__, observer.Order.from_db
        orders = self.capture()[0].context_data["orders"]
        original, other = orders._result_cache
        context = Context({"orders": orders, "order": original, "forloop": {"counter0": 0}})

        def interrupt(ctx):
            self.assertIs(ctx["order"], other)
            raise TimeoutError

        with (
            self.assertRaises(TimeoutError),
            observer.observe(),
            inject("exchange"),
            patch.object(Variable, "resolve", side_effect=interrupt),
        ):
            target.render(context)
        self.assertIs(context["order"], original)
        self.assertIs(target.filter_expression.filters, filters)
        self.assertEqual((VariableNode.render, BaseContext.__getitem__, observer.Order.from_db), before)
        self.assertEqual(run.condition(self.client, self.ledger, 2, "native")["verdict"], "pass")

    def test_repeatable_public_snapshot(self):
        self.assertEqual(self.data["verdicts"], {"pass": 2, "fail": 5, "unknown": 8})
        for row in self.rows.values():
            self.assertEqual(row["plain_selects"], row["observed_selects"])
            self.assertEqual(row["rows"], row["line_selects"])
        text = run.encode(self.data)
        self.assertNotRegex(text, "R00|S001|4200|5700|GBP|SELECT|sample")
        self.assertNotIn(sys.prefix, text)
        self.assertNotIn(str(run.ROOT), text)
        self.assertEqual(text.encode(), run.OUTPUT.read_bytes())


if __name__ == "__main__":
    unittest.main()
