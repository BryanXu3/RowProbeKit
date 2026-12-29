"""Exercise the actual API route, the scoped hooks, the controls and the CLI in isolation."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from integrations.drf_orders import protocol  # noqa: E402

INVOICES, JOBS = protocol.schedule()
protocol.configure(INVOICES)

from django.db import connection  # noqa: E402
from rest_framework.mixins import ListModelMixin, RetrieveModelMixin  # noqa: E402
from rest_framework.renderers import JSONRenderer  # noqa: E402
from rest_framework.test import APIClient  # noqa: E402

from integrations.drf_orders import audit, controls, observer, replay, service  # noqa: E402


def client(job):
    api = APIClient()
    api.force_authenticate(user=SimpleNamespace(buyer=job.buyer, is_authenticated=True))
    return api


def cli(*args):
    return subprocess.run(
        [sys.executable, "-IB", str(protocol.HERE / "run.py"), *args],
        capture_output=True,
        timeout=60,
        check=False,
    )


class EndpointTests(unittest.TestCase):
    def test_native_viewset_uses_both_stock_mixins_and_the_stock_renderer(self):
        self.assertIs(service.Orders.list, ListModelMixin.list)
        self.assertIs(service.Orders.retrieve, RetrieveModelMixin.retrieve)
        for arms in JOBS.values():
            job = arms["native"][0]
            response = client(job).get(job.url)
            self.assertIs(type(response.accepted_renderer), JSONRenderer)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(replay.unpack(response.json(), job), tuple(row.pence for row in job.rows))

    def test_authenticated_scope_and_read_only_store(self):
        first = JOBS["detail"]["native"][0]
        second = next(j for j in JOBS["detail"]["native"] if j.buyer != first.buyer)
        self.assertEqual(client(first).get(second.url).status_code, 404)
        self.assertEqual(APIClient().get(first.url).status_code, 403)
        self.assertEqual(client(first).post(first.url).status_code, 405)
        with connection.cursor() as cursor:
            cursor.execute("PRAGMA query_only")
            self.assertEqual(cursor.fetchone(), (1,))

    def test_five_second_pages_follow_the_link_back_to_page_one(self):
        jobs = [job for job in JOBS["list"]["native"] if job.page == 2]
        self.assertEqual(len(jobs), 5)
        for job in jobs:
            data = client(job).get(job.url).json()
            self.assertEqual(data["previous"], "http://testserver/orders/")
            self.assertEqual(replay.unpack(data, job), tuple(row.pence for row in job.rows))
            data["next"] = "unverified"
            with self.assertRaises(ValueError):
                replay.unpack(data, job)

    def test_wrong_key_unknown_column_and_boolean_amount_are_rejected(self):
        job = JOBS["detail"]["native"][0]
        data = client(job).get(job.url).json()
        for bad in ({"pence": True}, {"order": None}, {"note": "omitted"}):
            with self.assertRaises(ValueError):
                replay.unpack({**data, **bad}, job)
        with self.assertRaises(ValueError):
            json.loads('{"order":"one","order":"two"}', object_pairs_hook=replay.unique)

    def test_scoped_hooks_restore_model_and_view_after_an_exception(self):
        original = service.Order.from_db
        job = JOBS["list"]["renderer_equal"][0]
        with (
            self.assertRaisesRegex(RuntimeError, "interrupted"),
            observer.observe(service.Orders, service.Order),
            controls.apply(job, "renderer_equal"),
        ):
            raise RuntimeError("interrupted")
        self.assertEqual(service.Order.from_db, original)
        self.assertIs(service.Orders.serializer_class, service.OrderSerializer)
        self.assertEqual(service.Orders.renderer_classes, (JSONRenderer,))

    def test_dual_query_counts_must_agree(self):
        job = JOBS["detail"]["native"][0]
        with patch.object(replay.Selects, "trace", lambda self, sql: None), self.assertRaises(ValueError):
            replay.request(job, "native", True)
        self.assertEqual(replay.request(job, "native", True)[1], 1)

    def test_source_is_bound_by_object_identity_and_one_price_event(self):
        job = JOBS["list"]["equal_swap"][0]
        with observer.observe(service.Orders, service.Order) as trace:
            response = client(job).get(job.url)
        row = job.rows[0]
        pence = response.json()["results"][0]["pence"]
        self.assertEqual(trace.source(job.buyer, row.order, pence), row.order)
        self.assertIsNone(trace.source("different-buyer", row.order, pence))
        self.assertIsNone(trace.source(job.buyer, row.order, pence + 1))
        trace.prices.append(trace.prices[0])
        self.assertIsNone(trace.source(job.buyer, row.order, pence))
        trace.prices.pop()
        trace.loaded[0][0].pence += 1
        self.assertIsNone(trace.source(job.buyer, row.order, pence))

    def test_missing_model_field_does_not_requery(self):
        job = JOBS["detail"]["native"][0]
        with observer.observe(service.Orders, service.Order) as trace:
            client(job).get(job.url)
        del trace.loaded[0][0].pence
        with connection.execute_wrapper(lambda *_: self.fail("Trace issued SQL")):
            self.assertIsNone(trace.source(job.buyer, job.rows[0].order, job.rows[0].pence))

    def test_identical_late_rewrite_evades_the_combined_check(self):
        job = JOBS["list"]["after_render"][0]
        plain = replay.request(job, "native", False)[0]
        rewritten, _, traced = replay.request(job, "after_render", True)
        self.assertEqual(plain, rewritten)
        self.assertEqual(sum(traced[1]), 2)
        self.assertTrue(all(check[2] == "pass" for check in traced[0]))

    def test_late_transform_variants_produce_the_same_bytes_and_distinct_judgments(self):
        for job in JOBS["list"]["after_render"]:
            body = replay.request(job, "native", False)[0]
            for arm, wrong, review in (
                ("after_render", 0, 0),
                ("tag_identity", 0, 0),
                ("tagged_swap", 2, 0),
                ("tag_loss", 0, 2),
            ):
                final, _, traced = replay.request(job, arm, True)
                self.assertEqual(final, body)
                self.assertTrue(all(check[:2] == ("pass", "pass") for check in traced[0]))
                self.assertEqual(sum(check[2] == "fail" for check in traced[0]), wrong)
                self.assertEqual(sum(check[2] == "review" for check in traced[0]), review)

    def test_terminal_requires_one_call_unchanged_bytes_and_upstream_sources(self):
        from integrations.drf_orders.terminal import LastRewrite

        trace = LastRewrite()
        fields = (("A", 42, "A"), ("B", 42, "B"))
        data = {"results": [{"order": "A", "pence": 42}, {"order": "B", "pence": 42}]}
        self.assertEqual(trace.sources(fields, b""), {})
        body = trace.render(data, lambda value: value)
        self.assertEqual(trace.sources(fields, body), {"A": "A", "B": "B"})
        self.assertEqual(trace.sources(fields, body + b" "), {})
        self.assertEqual(trace.sources(tuple(reversed(fields)), body), {})
        self.assertEqual(trace.sources((("A", 42, None), fields[1]), body), {"A": None, "B": "B"})
        trace.render(data, lambda value: value)
        self.assertEqual(trace.sources(fields, body), {})

    def test_extra_read_has_the_same_sql_count_as_a_wrong_source(self):
        equal = JOBS["detail"]["equal_swap"][0]
        self.assertEqual(equal, JOBS["detail"]["extra_read"][0])
        wrong = replay.paired(equal, "equal_swap", False)
        extra = replay.paired(equal, "extra_read", True)
        self.assertEqual((wrong.surplus, wrong.watched), (1, 2))
        self.assertEqual((extra.surplus, extra.watched), (1, 2))
        self.assertEqual([wrong.checks[0][2], extra.checks[0][2]], ["fail", "pass"])

    def test_full_replay_against_independent_counts(self):
        expected = audit.expected()["endpoints"]
        for endpoint, arms in JOBS.items():
            self.assertEqual(set(arms), set(expected[endpoint]))
            for arm, jobs in arms.items():
                with self.subTest(endpoint=endpoint, arm=arm):
                    self.assertEqual(replay.replay(arm, jobs), expected[endpoint][arm])


class CommandTests(unittest.TestCase):
    def test_gates_export_verification_and_safe_failure(self):
        self.assertEqual(cli("--case", "list", "after_render").returncode, 0)
        self.assertEqual(cli("--case", "detail", "detached").returncode, 3)
        self.assertEqual(cli("--case", "detail", "after_render").returncode, 2)
        args = ("--case", "list", "partial_swap")
        result = cli(*args)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["result"]["checks"]["combined"]["cells"]["review"], 6)
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / "download.json"
            output.write_bytes(result.stdout)
            self.assertEqual(cli(*args, "--verify", output).returncode, 1)
            output.write_text('{"unexpected":"unpublished payload"}', encoding="utf-8")
            bad = cli(*args, "--verify", output)
            self.assertEqual(bad.returncode, 2)
            self.assertEqual(bad.stdout, b"")
            self.assertNotIn(b"unpublished payload", bad.stderr)
            self.assertNotIn(str(output).encode(), bad.stderr)


if __name__ == "__main__":
    unittest.main()
