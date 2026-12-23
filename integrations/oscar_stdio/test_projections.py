"""Portable checks. These use only redacted counters or tiny, local example rows."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from integrations.oscar_orders.business import Sample
from integrations.oscar_reads.bridge import Delivery
from integrations.oscar_stdio.measure import rank, summarize, validate
from integrations.oscar_stdio.playback import LENGTHS, ROOT, redact, schedule
from integrations.oscar_stdio.reconcile import check_steps, read_evidence, summary
from rowprobekit import canonical, load


class Projections(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.marker = self.folder / "closed.json"
        self.marker.write_bytes(b'{"closed":true}\n')
        self.refs = ["1" * 32, "2" * 32]
        self.lines = [{"ref": ref, "seq": i + 1} for i, ref in enumerate(self.refs)]
        self.data = self.folder / "evidence.ndjson"

    def write(self, rows):
        self.data.write_bytes(b"".join(canonical(row) + b"\n" for row in rows))

    def test_join_is_ordered_contiguous_and_complete(self):
        self.write(self.lines)
        self.assertEqual(read_evidence(self.folder, self.refs), self.lines)
        left, right = self.lines
        for rows in (
            [right, left],
            [left, left],
            [left],
            [left, right, right],
            [left, dict(right, seq=1)],
            [dict(left, seq=True), right],
            [left, dict(right, ref="a" * 32)],
        ):
            self.write(rows)
            with self.assertRaises(ValueError):
                read_evidence(self.folder, self.refs)
        self.write([left, dict(right, ref=left["ref"])])
        with self.assertRaises(ValueError):
            read_evidence(self.folder, [left["ref"]] * 2)

    def test_shutdown_must_be_confirmed(self):
        self.write(self.lines)
        self.marker.write_text("ok")
        with self.assertRaises(ValueError):
            read_evidence(self.folder, self.refs)
        self.marker.unlink()
        with self.assertRaises(ValueError):
            read_evidence(self.folder, self.refs)

    def test_file_is_bounded_and_duplicate_fields_rejected(self):
        self.write(self.lines)
        raw = self.data.read_bytes()
        for data in (
            raw.rstrip(),
            raw + b"\n",
            raw.replace(b'"seq":', b'"seq":0,"seq":'),
            b" " * 2100 + raw,
        ):
            self.data.write_bytes(data)
            with self.assertRaises(ValueError):
                read_evidence(self.folder, self.refs)

    def test_tied_reply_and_matching_ticket_do_not_hide_the_cache(self):
        item = Delivery(("ok", 39403, "newOrder"), [], ["oldOrder"], True, 0)
        out, row = redact(item, {"order": "newOrder", "pence": 39403})
        self.assertEqual(out, {"status": "ok", "data": {"pence": 39403}})
        self.assertEqual(row["label"], "match")
        self.assertFalse(row["database"]["complete"])
        self.assertEqual(row["combined"]["other"], 1)
        for value in (b"oldOrder", b"newOrder", b"39403", b"pence"):
            self.assertNotIn(value, canonical(row))

    def test_refusal_may_still_have_received_a_row(self):
        out, row = redact(Delivery(("denied", None, None), ["oldOrder"], [], True, 1), None)
        self.assertEqual(out, {"status": "denied"})
        self.assertEqual(row["database"]["other"], 1)
        self.assertEqual(row["combined"]["count"], 1)

    def test_changed_service_result_or_delivery_cannot_be_reconciled(self):
        plan = schedule(Sample(), "demo")
        records = [({"status": "denied"}, {"other": 0})] * 48
        for edited in (({"status": "ok"}, {"other": 0}), ({"status": "denied"}, {"other": False})):
            remote = [edited] + records[1:]
            with self.assertRaisesRegex(ValueError, "Reply or record mismatch"):
                check_steps(plan, records, remote, "demo")
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            check_steps(plan, records[:-1], records, "demo")

    def test_fixed_order_and_denominator(self):
        sample = Sample()
        for scope, n in LENGTHS.items():
            plan = schedule(sample, scope)
            self.assertEqual(len(plan), n)
            self.assertEqual(sum(step.bill is None for step in plan), n // 4)
            self.assertEqual([s.attempt for s in plan[:8]], [1] * 4 + [2] * 4)
            self.assertEqual([s.index for s in plan[:8]], [0, 1, 2, 3] * 2)
        with self.assertRaises(ValueError):
            schedule(sample, "unexpected")

    def test_aggregates_match_the_database_and_cache_study(self):
        full = load(ROOT / "results.json")
        self.assertEqual(full, summary("full", full["groups"], full["mcp_protocol"]))
        reads = load(ROOT.parent / "oscar_reads" / "results.json")["totals"]
        self.assertEqual({k: full["per_transport"][k] for k in reads}, reads)
        full["groups"]["matched"]["unseen_in_reply"] -= 1
        with self.assertRaises(ValueError):
            summary("full", full["groups"], full["mcp_protocol"])

    def test_all_recorded_call_timings_are_accounted_for(self):
        data = validate(load(ROOT / "timing.json"))
        self.assertEqual(rank([4, 3, 1, 2], 50), 2)
        self.assertEqual(rank(list(range(1, 21)), 95), 19)
        self.assertEqual(data["summary"]["stdio_calls"]["n"], 6912)
        data["rounds_ns"][0]["direct_calls"].pop()
        with self.assertRaises(ValueError):
            summarize(data["rounds_ns"])

    def test_cost_summary_is_not_editable_in_isolation(self):
        data = json.loads((ROOT / "timing.json").read_bytes())
        data["summary"]["medians_ns"]["check"] += 1
        with self.assertRaises(ValueError):
            validate(data)
