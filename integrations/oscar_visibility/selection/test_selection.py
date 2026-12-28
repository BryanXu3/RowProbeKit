"""Live Oscar pages, final Django output, independent controls and redacted cost accounting."""

import sys
import unittest
from copy import copy
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from integrations.oscar_visibility.selection import card, run
from integrations.oscar_visibility.store import PRIOR, Reads, first_page, open_store


class SelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shop = cls.enterClassContext(open_store())
        cls.data = run.measure(cls.shop)
        cls.rows = {(r["case"], r["mode"]): r for r in cls.data["rows"]}

    def same_price_page(self):
        user, _, later = self.shop.seed(PRIOR)
        first = tuple(first_page(user))
        self.shop.publish(later)
        return first[0], tuple(first_page(user))

    def test_same_page_and_same_amount_can_hide_a_wrong_display(self):
        current, honest, wrong = (self.rows["equal", m] for m in ("normal", "honest_old", "wrong_display"))
        for row in (current, honest, wrong):
            self.assertEqual((row["reply"], row["page_rows"], row["fetched_rows"]), ("match", 2, 2))
            self.assertEqual(row["binding"], "bound")
        self.assertEqual(current["paired"], "pass")
        self.assertEqual(honest["declared"]["finding"], "wrong_origin")
        self.assertEqual((wrong["claim"], wrong["displayed"]), ("latest", "older"))
        self.assertEqual(
            (wrong["declared"]["verdict"], wrong["observed"]["finding"]), ("pass", "wrong_origin")
        )
        contrast = self.rows["different", "wrong_display"]
        self.assertEqual((contrast["reply"], contrast["declared"]["finding"]), ("different", "wrong_reply"))
        self.assertEqual(contrast["observed"]["finding"], "wrong_origin")

    def test_observing_only_the_display_would_miss_a_wrong_claim(self):
        for case in run.CASES:
            row = self.rows[case, "wrong_claim"]
            self.assertEqual((row["claim"], row["displayed"]), ("older", "latest"))
            self.assertEqual((row["declared"]["verdict"], row["observed"]["verdict"]), ("fail", "pass"))
            self.assertEqual(row["paired"], "fail")

    def test_a_hidden_call_can_match_the_whole_body_but_use_the_wrong_object(self):
        earlier, page = self.same_price_page()
        witness = card.Selection()
        context = {"orders": page}
        body, direct = card.render(card.HIDDEN, context, witness.amount)
        self.assertEqual(len(witness.events), 1)
        self.assertIs(witness.events[0][0], page[0])
        self.assertEqual(body, witness.events[0][1])
        self.assertEqual(run.mark_display(card.HIDDEN, context, earlier), "older")
        self.assertEqual(witness.resolve(page, body, direct), (None, "unbound_output"))
        self.assertEqual(self.rows["equal", "hidden"]["paired"], "review")
        self.assertEqual(self.rows["different", "hidden"]["paired"], "fail")

    def test_duplicate_events_changed_outputs_and_copied_models_cannot_bind(self):
        _, page = self.same_price_page()
        substitute = copy(page[0])
        self.assertEqual(substitute, page[0])
        self.assertIsNot(substitute, page[0])
        witness = card.Selection()
        body, direct = card.render(card.SUBSTITUTE, {"substitute": substitute}, witness.amount)
        self.assertEqual(witness.resolve(page, body, direct), (None, "unbound_object"))
        self.assertEqual(self.rows["equal", "substitute"]["paired"], "review")
        witness = card.Selection()
        body, direct = card.render(card.FIRST, {"orders": page}, witness.amount)
        self.assertEqual(witness.resolve(page, body + "0", direct), (None, "changed_output"))
        witness.amount(page[0])
        self.assertEqual(witness.resolve(page, body, direct), (None, "unbound_output"))

    def test_missing_proof_reuse_and_render_errors_stay_distinct(self):
        for case in run.CASES:
            missing, reuse, broken = (self.rows[case, m] for m in ("missing_rows", "reuse", "broken"))
            self.assertEqual((missing["page_rows"], missing["fetched_rows"]), (2, None))
            self.assertEqual((reuse["displayed"], reuse["fetched_rows"]), ("reused", 0))
            self.assertEqual((broken["displayed"], broken["selects"]), ("error", 2))
            for channel in ("declared", "observed"):
                self.assertEqual(missing[channel]["finding"], "fetch_unknown")
                self.assertEqual(reuse[channel]["finding"], "reuse_possible")
                self.assertEqual(broken[channel]["finding"], "lookup_error")
                self.assertIsNone(broken[channel]["probe_selects"])

    def test_deferred_number_does_not_trigger_a_lookup_to_rebuild_identity(self):
        from oscar.apps.order.models import Order

        user, _, _ = self.shop.seed(None)
        row = Order.objects.only("total_incl_tax").get(user=user)
        self.assertIn("number", row.get_deferred_fields())
        trace, witness = Reads(), card.Selection()
        with trace.watch(self.shop.reader):
            body, direct = card.render(card.FIRST, {"orders": (row,)}, witness.amount)
            self.assertEqual(witness.resolve((row,), body, direct), (None, "missing_key"))
        self.assertEqual(trace.selects, 0)

    def test_late_materialization_is_an_extra_query_and_a_distinct_object(self):
        controls = self.data["indexing_control"]
        self.assertEqual([(c["selects"], c["page_rows"]) for c in controls], [(2, 1), (3, 3), (2, 2)])
        self.assertTrue(controls[1]["equal"])
        self.assertFalse(controls[1]["identical"])
        self.assertTrue(controls[2]["identical"])

    def test_reproducible_totals_redaction_and_status_conservation(self):
        self.assertEqual(set(self.rows), set(product(run.CASES, run.MODES)))
        self.assertEqual(self.data["stale"], 8)
        self.assertEqual(self.data["stale_passed"], {"declared": 2, "observed": 0, "paired": 0})
        self.assertEqual(self.data["from_pass"], {"pass": 2, "fail": 1, "review": 3})
        self.assertEqual(self.data["paired_verdicts"], {"pass": 2, "fail": 9, "review": 5, "error": 2})
        for channel, probes in (("declared", 28), ("observed", 20)):
            self.assertEqual(
                self.data["costs"][channel],
                {
                    "first": 72,
                    "writer": 36,
                    "lookup": 64,
                    "probe": probes,
                    "marker": 0,
                    "marker_renders": 32,
                },
            )
        text = run.encode(self.data)
        self.assertEqual(text.encode(), run.OUTPUT.read_bytes())
        for private in (
            self.shop.reader.settings_dict["NAME"],
            "fixture-",
            "unit-",
            "4200",
            "5700",
            "SELECT ",
            "GBP",
        ):
            self.assertNotIn(private, text)


if __name__ == "__main__":
    unittest.main()
