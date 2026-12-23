"""Portable counterexamples for the two separate evidence paths."""

import json
import unittest

from integrations.oscar_reads.benchmark import check_timing
from integrations.oscar_reads.bridge import CacheReads, Delivery
from integrations.oscar_reads.case import receipt
from integrations.oscar_reads.score import judge
from integrations.oscar_reads.study import ROOT, validate
from rowprobekit import InputError, canonical, load

BILL = {"order": "orderB", "pence": 3200}


def pair(*, sql=(), cache=(), label="orderB", price=3200, complete=True):
    return [Delivery(("ok", price, label), list(sql), list(cache), complete, 1) for _ in range(2)]


class IndependentReads(unittest.TestCase):
    def test_current_label_cannot_prove_the_cached_order(self):
        self.assertEqual(
            judge(pair(cache=("orderA",)), BILL),
            {"reply": "pass", "screen": "pass", "database": "review", "combined": "fail"},
        )
        self.assertEqual(judge(pair(cache=("orderB",)), BILL)["combined"], "pass")

    def test_correct_ticket_cannot_hide_a_second_row(self):
        actual = pair(sql=("orderB", "orderA"))
        self.assertEqual(judge(actual, BILL)["screen"], "pass")
        self.assertEqual(judge(actual, BILL)["database"], "fail")
        self.assertEqual(judge(pair(sql=("orderB", "orderB")), BILL)["combined"], "pass")

    def test_unknown_is_not_a_match_and_does_not_erase_evidence(self):
        for attempts in (pair(sql=(None,)), pair(cache=(None,)), pair(sql=("orderB",), complete=False)):
            self.assertEqual(judge(attempts, BILL)["combined"], "review")
        self.assertEqual(judge(pair(sql=(None, "orderA"), complete=False), BILL)["combined"], "fail")

    def test_absent_db_delivery_alone_is_not_proof_of_a_failure(self):
        self.assertEqual(judge(pair(), BILL)["database"], "review")
        self.assertEqual(judge(pair(complete=False), BILL)["combined"], "review")
        self.assertEqual(judge(pair(), BILL)["combined"], "fail")

    def test_wrong_reply_fails_even_with_the_right_rows(self):
        self.assertEqual(set(judge(pair(sql=("orderB",), price=1700), BILL).values()), {"fail"})

    def test_either_attempt_can_show_an_error(self):
        good, bad = pair(sql=("orderB",))[0], pair(cache=("orderA",))[0]
        for attempts in ((good, bad), (bad, good)):
            self.assertEqual(judge(attempts, BILL)["combined"], "fail")
        with self.assertRaises(InputError):
            judge([good], BILL)

    def test_denial_fails_even_if_an_unknown_row_was_already_returned(self):
        deny = ("denied", None, None)
        empty = Delivery(deny, [], [], True, 0)
        self.assertEqual(set(judge([empty, empty], None).values()), {"pass"})
        for leaked in (Delivery(deny, [None], [], True, 1), Delivery(deny, [], ["orderB"], True, 0)):
            self.assertEqual(judge([empty, leaked], None)["combined"], "fail")
        self.assertEqual(judge(pair(sql=("orderB",)), None)["reply"], "fail")

    def test_display_error_does_not_change_actual_read_policy(self):
        outcome = judge(pair(sql=("orderB",), label="orderA"), BILL)
        self.assertEqual((outcome["screen"], outcome["combined"]), ("fail", "pass"))
        self.assertEqual(judge(pair(sql=("orderB",), label=None), BILL)["screen"], "review")

    def test_cache_logs_only_successful_deliveries(self):
        cache = CacheReads({}, frozenset({"orderA"}))
        cache[1] = ("orderA", 10)
        cache[2] = ("orderB", 20)
        with self.assertRaises(KeyError):
            _ = cache[3]
        self.assertEqual(cache.hits, [])
        self.assertEqual((cache[1], cache[2]), (("orderA", 10), ("orderB", 20)))
        self.assertEqual(cache.hits, ["orderA", None])

    def test_redacted_receipts_and_counts(self):
        data = validate(load(ROOT / "results.json"))
        self.assertEqual(data["totals"]["calls"], 5376)
        for group, record in data["groups"].items():
            for mode, row in record["per_pair"].items():
                encoded = canonical(receipt(group, record["pairs"], mode, row))
                for key in (b'"buyer"', b'"order"', b'"pence"', b'"ticket"', b'"sql"', b'"number"'):
                    self.assertNotIn(key, encoded)
        data["groups"]["matched"]["per_pair"]["mixed"]["steps"][1]["hits"] = 0
        with self.assertRaises(ValueError):
            validate(data)

    def test_timing_evidence_preserves_the_denominator_and_all_orders(self):
        data = check_timing(json.loads((ROOT / "benchmark.json").read_bytes()))
        self.assertEqual(data["rounds"], 12)
        data["ordering"][0] = data["ordering"][1]
        with self.assertRaises(ValueError):
            check_timing(data)

    def test_invalid_status_cannot_be_silently_relabelled(self):
        attempts = pair(sql=("orderB",))
        attempts[1].response = ("no-proof", None, None)
        with self.assertRaises(ValueError):
            judge(attempts, BILL)
