"""Exercise value-only SQLite histories with local, synthetic business data."""

import json
import os
import sqlite3
import subprocess
import sys
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import rowprobekit
from rowprobekit import (
    HistoryTrial,
    InputError,
    LookupRefused,
    LookupSequence,
    LookupUnavailable,
    denied,
    history_findings,
    load,
    ok,
)
from rowprobekit.cli import main
from rowprobekit.query import pickup_fixture

DEPOT = "PRIVATE-depot 北🌱 \"'\n\\ @@INPUT@@ @@METHOD@@"


def inventory():
    return {
        "format": "rowprobekit/keys-v1",
        "match": ["depot", "item"],
        "unique": [["item"]],
        "project": ["message"],
        "omit": ["item"],
        "target": "PrivateTarget",
        "records": {
            "PrivateOther": {"depot": DEPOT, "item": 1, "message": "PRIVATE-low"},
            "PrivateTwin": {"depot": DEPOT, "item": 2, "message": "PRIVATE-full"},
            "PrivateTarget": {"depot": DEPOT, "item": 3, "message": "PRIVATE-full", "unused": "HIDDEN"},
        },
    }


def changes():
    return {
        key: {"message": f"EDITED-{i} </script> 🌿\x00\n\\' @@INPUT@@ @@METHOD@@"}
        for i, key in enumerate(inventory()["records"])
    }


def inventory_service(db):
    """An independent application lookup. Its only successful output is the message."""

    def read(request):
        if not request["allowed"]:
            raise LookupRefused("PRIVATE-reason")
        sql = "SELECT message FROM records WHERE depot = :depot AND item = :item"
        return dict(db.execute(sql, request["where"]).fetchone())

    return read


class LookupSequenceTests(TestCase):
    def test_equal_values_hide_both_cache_errors_until_one_record_changes(self):
        for method, counts in (("shared", (1, 2)), ("repeat", (2,))):
            with self.subTest(method=method):
                check = LookupSequence(pickup_fixture(), method=method)
                self.assertNotIn("row_key", check.sql)
                self.assertIn(":ticket", check.sql)
                report = check.compare()
                self.assertEqual(report["summary"]["before"]["all"]["pass"], 27)
                self.assertEqual(report["summary"]["after"]["cold"]["pass"], 9)
                self.assertFalse(any(step["trace"] for step in report["steps"]))
                expected = {
                    (f"{dataset}-{start}",) * count + (f"{dataset}-{end}",)
                    for dataset in ("editFirst", "editNext")
                    for start, end in (("first", "next"), ("next", "first"))
                    for count in counts
                }
                findings = history_findings(report)
                self.assertEqual({tuple(f["prefix"]) for f in findings}, expected)
                self.assertEqual({(f["reply"], f["origin"]) for f in findings}, {("different", "off")})

    def test_revocation_after_a_cache_hit_and_safe_control(self):
        late = LookupSequence(pickup_fixture(), method="late").compare()
        findings = history_findings(late)
        self.assertEqual(
            {tuple(f["prefix"]) for f in findings},
            {
                (f"{dataset}-next",) * count + (f"{dataset}-stop",)
                for dataset in ("base", "editFirst", "editNext")
                for count in (1, 2)
            },
        )
        self.assertEqual({(f["reply"], f["cold"]) for f in findings}, {("unexpected_reply", "pass")})
        safe = LookupSequence(pickup_fixture(), method="safe").compare()
        self.assertEqual(safe["verdict"], "pass")
        self.assertEqual(safe["plan_sha256"], late["plan_sha256"])

    def test_automatic_prime_prefers_equal_output_and_requires_a_collision(self):
        self.assertEqual(LookupSequence(inventory()).prime, "PrivateTwin")
        with self.assertRaises(InputError):
            LookupSequence(inventory(), omit=[])
        for prime in ("PrivateTarget", "PrivateMissing"):
            with self.subTest(prime=prime), self.assertRaises(InputError):
                LookupSequence(inventory(), prime=prime)
        kept = LookupSequence(inventory(), prime="PrivateTwin", omit=[])
        self.assertEqual(kept.compare()["verdict"], "pass")
        other = LookupSequence(inventory(), prime="PrivateOther")
        self.assertIn(["base-first", "base-next"], [f["prefix"] for f in history_findings(other.compare())])

    def test_independent_service_gets_only_business_inputs_and_one_read_only_db_per_path(self):
        check = LookupSequence(inventory(), edits=changes())
        sessions, closed = [], []

        @contextmanager
        def service(db):
            requests = []
            sessions.append((db, requests))
            with self.assertRaises(sqlite3.DatabaseError):
                db.execute("UPDATE records SET message = 'changed'")
            lookup = inventory_service(db)

            def read(request):
                requests.append(request)
                return lookup(request)

            try:
                yield read
            finally:
                db.execute("SELECT message FROM records")
                closed.append(db)

        report = check.compare(service, reference=check.sample, before="previous", after="replacement")
        self.assertEqual(report["verdict"], "pass")
        self.assertEqual(report["summary"]["before"]["all"]["fail"], 8)
        self.assertEqual(len(set(closed)), len(check.trial.paths) * 2)
        self.assertEqual(closed, [db for db, _ in sessions])
        for (db, requests), path in zip(sessions, check.trial.paths * 2, strict=True):
            with self.assertRaises(sqlite3.ProgrammingError):
                db.execute("SELECT 1")
            expected = [
                {
                    "allowed": not step.endswith("-stop"),
                    "where": {"depot": DEPOT, "item": 2 if step.endswith("-first") else 3},
                }
                for step in path
            ]
            self.assertEqual(requests, expected)

    def test_capture_freezes_edits_and_replay_binds_order_and_unqueried_rows(self):
        data, edits = inventory(), changes()
        check = LookupSequence(data, edits=edits)
        data["records"].clear()
        edits.clear()
        before = check.capture("control", inventory_service)
        after = check.capture("shared", check.sample)
        cold = {r["path"][0]: r["results"][0] for r in before["runs"] if len(r["path"]) == 1}
        for label in ("base", "editFirst", "editNext"):
            self.assertEqual(cold[label + "-stop"], denied())
            for alias, key in (("first", "PrivateTwin"), ("next", "PrivateTarget")):
                changed = label == "edit" + alias.title()
                value = changes()[key] if changed else {"message": "PRIVATE-full"}
                self.assertEqual(cold[label + "-" + alias], ok(value))
        replay = HistoryTrial(check.trial.plan)
        self.assertEqual(replay.assess(before, after), check.compare())
        reordered, different = inventory(), inventory()
        reordered["records"] = dict(reversed(reordered["records"].items()))
        different["records"]["PrivateOther"]["message"] = "PRIVATE-empty"
        for other in (
            LookupSequence(reordered, edits=changes()),
            LookupSequence(different, edits=changes()),
            LookupSequence(inventory(), edits=changes(), prime="PrivateTwin", omit=[]),
            LookupSequence(inventory()),
        ):
            with self.subTest(digest=other.trial.digest), self.assertRaises(InputError):
                other.trial.assess(before, after)

    def test_refusals_and_interruptions_have_different_outcomes(self):
        check = LookupSequence(inventory())
        for signal, verdict, replies in (
            (LookupRefused, "fail", ["unexpected_denial", "unexpected_denial"]),
            (LookupUnavailable, "review", ["unavailable", "skipped"]),
            (TimeoutError, "review", ["unavailable", "skipped"]),
        ):
            with self.subTest(signal=signal):

                def read(request, error=signal):
                    raise error("PRIVATE-service")

                report = check.compare(lambda db: read)
                self.assertEqual(report["verdict"], verdict)
                path = next(p for p in report["paths"] if p["path"] == ["base-first", "base-next"])
                self.assertEqual([[c["reply"] for c in row] for row in path["after"]], [replies, replies])
                self.assertNotIn("PRIVATE-", str(report))

    def test_setup_and_handler_errors_are_redacted_and_connections_are_closed(self):
        check = LookupSequence(inventory())

        async def async_call(arg):
            raise AssertionError("async call was awaited")

        def broken(arg):
            raise InputError("PRIVATE-application")

        def refused_setup(db):
            raise LookupRefused("PRIVATE-setup")

        @contextmanager
        def broken_teardown(db):
            yield inventory_service(db)
            raise LookupUnavailable("PRIVATE-close")

        for start in (
            refused_setup,
            async_call,
            lambda db: async_call,
            lambda db: broken,
            lambda db: lambda request: ["PRIVATE-invalid"],
            broken_teardown,
        ):
            with self.subTest(start=start):
                opened = []

                def connect(db, factory=start, connections=opened):
                    connections.append(db)
                    return factory(db)

                with self.assertRaisesRegex(InputError, "pass 1, path 1, step 1") as error:
                    check.capture("local", connect)
                self.assertNotIn("PRIVATE-", str(error.exception))
                self.assertIsNone(error.exception.__context__)
                self.assertEqual(len(opened), 1)
                with self.assertRaises(sqlite3.ProgrammingError):
                    opened[0].execute("SELECT 1")


class LookupSequenceCLITests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(prefix="lookup sequence ")))
        self.keys, self.edits = self.root / "keys.json", self.root / "edits.json"
        self.keys.write_text(json.dumps(inventory()), encoding="utf-8")
        self.edits.write_text(json.dumps(changes()), encoding="utf-8")

    def assert_redacted(self, text):
        for marker in (*inventory()["records"], "PRIVATE-", "HIDDEN", "EDITED-", "@@INPUT@@", "@@METHOD@@"):
            self.assertNotIn(marker, text)

    def history(self, status, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = main(["history", *map(str, args)])
        self.assertEqual(result, status, err.getvalue())
        self.assertEqual(bool(err.getvalue()), status == 2)
        self.assert_redacted(out.getvalue() + err.getvalue())
        return out.getvalue()

    def child(self, status, *args):
        root = Path(rowprobekit.__file__).resolve().parents[1]
        result = subprocess.run(
            [sys.executable, "-B", *args],
            cwd=self.root,
            env={**os.environ, "PYTHONPATH": str(root)},
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
        )
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, status, output)
        self.assert_redacted(output)
        return output

    def test_private_script_preserves_literal_inputs_and_reproduces_the_public_receipt(self):
        script, report_dir = self.root / "test_inventory.py", self.root / "receipt"
        example = LookupSequence(inventory(), edits=changes(), prime="PrivateOther", method="repeat")
        args = ("--keys", self.keys, "--prime", example.prime, "--edits", self.edits, "--method", "repeat")
        raw = self.history(1, *args, "--test", script, "--out", report_dir, "--json")
        report = json.loads(raw)
        self.assertEqual(report, example.compare())
        self.assertEqual(load(report_dir / "history.json"), report)
        for path in report_dir.iterdir():
            self.assert_redacted(path.read_text(encoding="utf-8"))
        private = script.read_text(encoding="utf-8")
        self.assertNotIn("HIDDEN", private)
        self.assertIn("EDITED-", private)
        self.assertIn("@@INPUT@@", private)
        self.child(1, script, "--out", "regenerated")
        receipt = self.root / "regenerated" / "history.json"
        self.assertEqual(load(receipt), report)
        self.history(1, *args, "--verify", receipt, "--expect-plan", example.trial.digest)
        self.history(2, "--keys", self.keys, "--expect-plan", example.trial.digest)
        script.write_text(private.replace('METHOD = "repeat"', 'METHOD = "safe"'), encoding="utf-8")
        unit = self.child(0, "-m", "unittest", "discover", "-s", self.root, "-p", script.name)
        self.assertIn("Ran 1 test", unit)

    def test_incompatible_options_and_bad_edits_never_create_a_private_script(self):
        script = self.root / "test_inventory.py"
        options = ("--keys", self.keys)
        for args in (
            ("--prime", "PrivateTwin"),
            ("--edits", self.edits),
            (*options, "--prime", "PrivateTarget"),
            (*options, "--method", "untraced"),
            (*options, "--depth", 2),
            (*options, "--path", "first", "next"),
            (*options, "--outputs-only"),
            (*options, self.keys, self.edits, self.edits),
        ):
            with self.subTest(args=args):
                self.history(2, *args, "--test", script)
        for invalid in ({}, {"message": 1}, {"message": "PRIVATE-full"}, {"item": 11}):
            with self.subTest(invalid=invalid):
                self.edits.write_text(json.dumps(changes() | {"PrivateTwin": invalid}), encoding="utf-8")
                self.history(2, *options, "--edits", self.edits, "--test", script)
        self.assertFalse(script.exists())
