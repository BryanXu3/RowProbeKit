"""Exercise the timed boundaries and offline arithmetic with synthetic nanoseconds."""

import unittest
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from integrations.oscar_orders.business import Sample

from . import rollup_cost
from .measure import fixed_plan
from .units import units


def _record():
    return {
        "protocol": sha256(Path(__file__).with_name("ROLLUP.md").read_bytes()).hexdigest(),
        "customers": 15,
        "pages": 20,
        "requests": 40,
        "orders": 205,
        "lines": 2660,
        "items": 59421,
        "order": [["lean", "sum"], ["sum", "lean"]] * 3,
        "samples_ns": {"lean": [10, 20, 30, 31, 50, 60], "sum": [9, 22, 15, 35, 48, 12]},
        "median_ns": {"lean": 30, "sum": 18},
        "paired_ns": [-1, 2, -15, 4, -2, -48],
        "delta_ns": -2,
    }


class RollupTiming(unittest.TestCase):
    def test_only_untraced_gets_between_ticks_and_every_page_checked(self):
        sample, amounts = Sample(), units()
        plan = fixed_plan(sample)
        record = _record()
        batches = [("lean", 400), ("sum", 500)]
        for i, pair in enumerate(record["order"]):
            batches.extend((method, record["samples_ns"][method][i]) for method in pair)
        ticks = iter(t for i, (_, ns) in enumerate(batches) for t in (i * 1000, i * 1000 + ns))
        events = []

        def clock():
            events.append("tick")
            return next(ticks)

        def login(buyer):
            events.append(("login", buyer))
            return buyer

        def get(client, page, *, method, trace):
            events.append((method, client, page, trace))
            return SimpleNamespace(buyer=client, number=page)

        def verify(job, page, quantities):
            self.assertIs(quantities, amounts)
            self.assertEqual((page.buyer, page.number), (job.buyer, job.page))
            events.append(("verify", job.buyer, job.page))

        store = SimpleNamespace(client=login, page=get)
        with (
            patch.object(rollup_cost, "perf_counter_ns", clock),
            patch.object(rollup_cost, "verify_items", verify),
        ):
            self.assertEqual(rollup_cost.measure(store, sample, amounts), record)

        buyers = sorted({job.buyer for job in plan})
        expected = []
        for method, _ in batches:
            expected.extend(("login", buyer) for buyer in buyers * 2)
            expected.append("tick")
            expected.extend((method, job.buyer, job.page, False) for job in plan * 2)
            expected.append("tick")
            expected.extend(("verify", job.buyer, job.page) for job in plan * 2)
        self.assertEqual(events, expected)

    def test_invalid_warmup_html_stops_the_run(self):
        store = SimpleNamespace(
            client=str, page=lambda *args, **kwargs: SimpleNamespace(status=200, html="")
        )
        with patch.object(rollup_cost, "perf_counter_ns", side_effect=[0, 10]):
            with self.assertRaisesRegex(ValueError, "No complete order table"):
                rollup_cost.measure(store, Sample(), units())

    def test_recompute_protocol_order_workload_and_paired_median(self):
        record = _record()
        self.assertIsNone(rollup_cost.validate_timing(record))
        for key, value in (
            ("order", record["order"][::-1]),
            ("requests", 20),
            ("items", 59420),
            ("median_ns", {"lean": 31, "sum": 18}),
            ("paired_ns", sorted(record["paired_ns"])),
            ("delta_ns", 18 - 30),
            ("extra", None),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                rollup_cost.validate_timing({**record, key: value})
        with patch.object(rollup_cost, "PROTOCOL_FILE") as protocol:
            protocol.read_bytes.return_value = b"changed rules"
            with self.assertRaises(ValueError):
                rollup_cost.validate_timing(record)

    def test_reject_missing_or_invalid_raw_samples(self):
        record = _record()
        for values in ([], [1] * 5, [1] * 7, [0] * 6, [-1] * 6, [1.0] * 6, [11, 20, 30, 31, 50, 60]):
            with self.subTest(values=values), self.assertRaises(ValueError):
                samples = {**record["samples_ns"], "lean": values}
                rollup_cost.validate_timing({**record, "samples_ns": samples})
        for invalid in (None, {}, {**record, "samples_ns": {"lean": [1] * 6}}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                rollup_cost.validate_timing(invalid)

    def test_no_boolean_substitutes_even_for_matching_zero_or_one(self):
        ones = {"lean": [1] * 6, "sum": [1] * 6}
        record = dict(
            _record(), samples_ns=ones, median_ns={"lean": 1, "sum": 1}, paired_ns=[0] * 6, delta_ns=0
        )
        self.assertIsNone(rollup_cost.validate_timing(record))
        for key, value in (
            ("samples_ns", {**ones, "sum": [True] * 6}),
            ("median_ns", {"lean": 1, "sum": True}),
            ("paired_ns", [False] * 6),
            ("delta_ns", False),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                rollup_cost.validate_timing({**record, key: value})
