"""Exercise the write path, active scope, missing evidence and local CLI."""

import json
import subprocess
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from integrations.drf_orders.protocol import schedule, setup_django  # noqa: E402

invoices, _ = schedule()
setup_django("integrations.drf_orders.ledger.service")

from django.db import connection  # noqa: E402
from rest_framework.test import APIClient  # noqa: E402

from integrations.drf_orders.ledger import audit, fixture, native, service  # noqa: E402
from integrations.drf_orders.ledger.observe import Origin, capture, observed  # noqa: E402

fixture.seed(invoices)
jobs = fixture.plan(invoices)


class LedgerNativeTests(unittest.TestCase):
    def tearDown(self):
        fixture.check_reset(invoices)
        self.assertEqual(service.Billing.strategy, "direct")

    def test_ledger_and_grant_after_commits(self):
        for event, trials in jobs.items():
            for trial in (trials[0], trials[-1]):
                with self.subTest(event=event), fixture.prepared(trial):
                    warm = trial.user()
                    rows = service.Entry.objects.filter(buyer=warm.buyer, cancelled=False)
                    before = rows.filter(minute__lte=warm.through).order_by("-minute").first()
                    self.assertEqual((before.order, before.version), (trial.warm.order, 1))
                    fixture.change_ledger(trial, True)
                    self.assertTrue(connection.get_autocommit())
                    user = trial.user(probe=True, advanced=True)
                    self.assertEqual(user.revision, 2 if event == "narrow" else 1)
                    clock = service.LedgerClock.objects.get(pk=user.buyer).revision
                    self.assertEqual(clock, {"narrow": 1, "restore": 3}.get(event, 2))
                    visible = list(rows.filter(minute__lte=user.through).order_by("-minute"))
                    self.assertEqual(tuple(r.order for r in visible), trial.visible)
                    if visible:
                        self.assertEqual(visible[0].pence, trial.expected.pence)
                        self.assertEqual(visible[0].version, trial.version)
                    else:
                        self.assertIsNone(trial.expected)

    def test_one_live_pair_per_policy_and_event(self):
        for key in fixture.STRATEGIES:
            for event, trials in jobs.items():
                for signal in fixture.SIGNALS:
                    t = trials[0]
                    expected = audit.control(
                        key, event, signal == "advanced", [(t.earlier.pence, t.later.pence)]
                    )
                    with self.subTest(key=key, event=event, signal=signal):
                        self.assertEqual(native.replay(key, [t], signal), expected)

    def test_no_inferred_evidence_even_when_key_contains_order_and_version(self):
        trial = jobs["backfill"][0]
        with patch.object(service.Billing, "strategy", "version"), fixture.prepared(trial):
            with patch("integrations.drf_orders.observer.Trace.source", return_value=None):
                warm = capture(trial.user(), True)
            fixture.change_ledger(trial, True)
            hit = capture(trial.user(probe=True, advanced=True), True)
            self.assertEqual((warm.origin, hit.origin), (Origin(), Origin()))
            self.assertEqual((hit.event, hit.meta, hit.amount), ("hit", 1, 0))
            self.assertEqual(native.score(trial, hit, "full")["verdict"], "review")

    def test_lost_or_modified_row_revision(self):
        row = jobs["restore"][0].later
        with observed() as bind:
            entry = service.Entry.objects.get(pk=row.order)
            entry.version += 1
            price = service.Billing.serializer_class(entry).data["pence"]
            self.assertEqual(bind(price), Origin(row.order))
        with observed() as bind:
            entry = service.Entry.objects.only("pence").get(pk=row.order)
            price = service.Billing.serializer_class(entry).data["pence"]
            self.assertEqual(bind(price), Origin())

    def test_row_id_alone_misses_the_same_value_restoration(self):
        trial = jobs["restore"][0]
        with patch.object(service.Billing, "strategy", "row"):
            warm, hit = native.session(trial, True, True)
        self.assertEqual(warm.origin, hit.origin)
        self.assertEqual(warm.content, hit.content)
        self.assertEqual(native.score(trial, hit, "full")["record"], "pass")
        self.assertEqual(native.score(trial, hit, "full")["verdict"], "fail")
        self.assertEqual(native.score(trial, hit, "id")["verdict"], "review")
        with patch.object(service.Billing, "strategy", "version"):
            _, refreshed = native.session(trial, False, True)
        self.assertEqual((refreshed.meta, refreshed.amount), (1, 1))
        self.assertEqual(refreshed.origin.version, 3)
        self.assertEqual(native.score(trial, refreshed, "full")["verdict"], "pass")

    def test_row_version_itself_must_advance(self):
        # Outside the matrix. A writer that bypasses the row token invalidates
        # the explicit assumption of the revalidation strategy.
        trial = jobs["correct"][0]
        with fixture.prepared(trial), patch.object(service.Billing, "strategy", "version"):
            capture(trial.user(), True)
            service.Entry.objects.filter(pk=trial.later.order).update(pence=trial.expected.pence)
            stale = capture(trial.user(), True)
            self.assertEqual(stale.event, "hit")
            self.assertEqual(native.score(trial, stale, "hidden")["verdict"], "fail")

    def test_empty_success_and_equal_new_order_are_distinct(self):
        first = jobs["empty"][0]
        same = next(t for t in jobs["append"] if t.equal_pair)
        with patch.object(service.Billing, "strategy", "cutoff"):
            _, stale = native.session(same, True, True)
            _, leak = native.session(first, True, True)
        self.assertEqual(native.score(same, stale, "hidden")["verdict"], "review")
        self.assertEqual(native.score(same, stale, "id")["verdict"], "fail")
        self.assertEqual(native.score(first, leak, "hidden")["verdict"], "fail")
        _, absent = native.session(first, True, True)
        self.assertEqual(absent.status, 404)
        self.assertEqual(native.score(first, absent, "full")["verdict"], "pass")
        malformed = replace(absent, content=b"{}")
        self.assertEqual(native.score(first, malformed, "full")["verdict"], "fail")
        self.assertEqual(native.score(same, absent, "full")["verdict"], "fail")

    def test_access_precedes_metadata_or_cache(self):
        user = jobs["repeat"][0].user()
        user.granted = False
        for policy in fixture.STRATEGIES:
            with (
                patch.object(service.Billing, "strategy", policy),
                patch.object(service.store, "get", side_effect=AssertionError("Unexpected cache read")),
            ):
                blocked = capture(user, True)
                self.assertEqual((blocked.status, blocked.meta, blocked.amount), (403, 0, 0))
        self.assertEqual(APIClient().get("/billing/").status_code, 403)

    def test_reject_ambiguous_inputs(self):
        with self.assertRaises(ValueError):
            fixture.plan([invoices[0], invoices[0]])
        with self.assertRaises(ValueError):
            fixture.plan([invoices[0], replace(invoices[0], order="other")])

    def test_cli_and_export(self):
        run = [sys.executable, "-IB", str(Path(__file__).with_name("run.py")), "--case"]

        def case(code, *args):
            proc = subprocess.run([*run, *args], capture_output=True, check=False, timeout=45)
            self.assertEqual(proc.returncode, code, proc.stderr)
            return proc.stdout

        red = ("row", "restore", "advanced")
        green = ("version", "restore", "held")
        raw = case(1, *red)
        case(3, "cutoff", "append", "held", "--equal", "--evidence", "hidden")
        case(2, *green, "--equal")
        self.assertEqual(case(3, *red, "--evidence", "id"), raw)
        self.assertEqual(json.loads(case(0, *green))["result"]["amount_selects"], 176)
        with TemporaryDirectory() as directory:
            target = Path(directory) / "control.json"
            for payload, code in ((raw, 1), (b'{"x":1,"x":1}', 2), (b" " * 8193, 2)):
                target.write_bytes(payload)
                case(code, *red, "--verify", str(target))
            target.write_bytes(raw)
            case(2, *green, "--verify", str(target))


if __name__ == "__main__":
    unittest.main()
