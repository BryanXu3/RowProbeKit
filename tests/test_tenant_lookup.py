"""The same order number and state can belong to two tenants at one branch."""

import json
import os
import subprocess
import sys
import unittest
from enum import Enum
from pathlib import Path
from tempfile import TemporaryDirectory

import rowprobekit
from rowprobekit import LookupRefused, QueryExample, load

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
KEYS = EXAMPLES / "tenants.keys.json"
EDITS = EXAMPLES / "tenants.edits.json"


class OrderState(Enum):
    OPEN = "open"
    CLOSED = "closed"


def order_status(db, request):
    if not request["allowed"]:
        raise LookupRefused()
    row = db.execute(
        "SELECT row_key, state FROM records "
        "WHERE tenant = :tenant AND branch = :branch AND order_no = :order_no",
        request["where"],
    ).fetchone()
    if row is None:
        raise LookupRefused()
    return {"state": OrderState(row["state"]).value}


def example(method, *, rotate=True):
    return QueryExample(
        load(KEYS), method=method, presence=True, no_match=True, rotate=rotate, edits=load(EDITS)
    )


class TenantLookupTests(unittest.TestCase):
    def test_first_depends_on_which_tenant_was_inserted_first(self):
        original = example("first", rotate=False)
        # Changing only tenant gives a real order. Only branch and order_no yield missing keys.
        self.assertEqual(original.absent_columns, ("branch", "order_no"))
        self.assertEqual(original.compare()["verdict"], "pass")

        rotated = example("first").compare()
        self.assertEqual(rotated["verdict"], "fail")
        self.assertEqual([case["gate"] for case in rotated["cases"]], ["pass", "fail", "pass"])
        wrong = rotated["cases"][1]
        self.assertEqual(wrong["output_delta"]["base"], "same")
        worlds = {w["id"]: w for w in wrong["after"]["worlds"]}
        self.assertEqual(worlds["base"]["codes"], ["SOURCE_MISMATCH"])
        self.assertIn("INVARIANT_CHANGED", worlds["other-02"]["codes"])
        self.assertIn("RESPONSIVE_STUCK", worlds["target"]["codes"])
        self.assertEqual(worlds["without-02"]["verdict"], "pass")
        for probe in ("absent-02", "absent-03"):
            self.assertEqual(worlds[probe]["status"], "denied")
            self.assertEqual([f["count"] for f in worlds[probe]["fetches"]], [0, 0])

    def test_filter_fetches_both_tenants_even_when_all_answers_are_correct(self):
        report = example("filter").compare()
        self.assertEqual(report["verdict"], "fail")
        for case in report["cases"]:
            self.assertEqual(set(case["output_delta"].values()), {"same"})
            base = case["after"]["worlds"][0]
            self.assertEqual(base["codes"], ["SOURCE_MISMATCH"])
            self.assertEqual([(f["matched"], f["other"]) for f in base["fetches"]], [(1, 1)] * 2)

    def test_exact_and_application_lookup_accept_the_same_legal_state_transitions(self):
        exact = example("exact")
        report = exact.compare()
        self.assertEqual(report["verdict"], "pass")
        self.assertEqual(exact.compare(order_status), report)
        events = exact.trial.capture("service", order_status)["events"]
        for probe, state in (("base", "open"), ("target", "closed"), ("other-02", "open")):
            states = {e["result"]["data"]["state"] for e in events if e["probe"] == probe}
            self.assertEqual(states, {state})

    def child(self, cwd, code, *args):
        # Preserve isolated wheel imports. For a source run, resolve PYTHONPATH before changing cwd.
        flags = ["-I"] if sys.flags.isolated else []
        package_root = Path(rowprobekit.__file__).resolve().parent.parent
        run = subprocess.run(
            [sys.executable, *flags, "-B", *args],
            cwd=cwd,
            env={**os.environ, "PYTHONPATH": str(package_root)},
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        self.assertEqual(run.returncode, code, run.stderr or run.stdout[:200])
        self.assertEqual(run.stderr, "")
        return run.stdout

    def test_cli_and_standalone_private_test_reproduce_the_api_report(self):
        for method, rotate, code in (
            ("first", False, 0),
            ("first", True, 1),
            ("filter", True, 1),
            ("exact", True, 0),
        ):
            with self.subTest(method=method, rotate=rotate), TemporaryDirectory() as tmp:
                root = Path(tmp)
                script = root / "test_tenants.py"
                args = ["-m", "rowprobekit", "query", KEYS, "--method", method, "--presence", "--no-match"]
                if rotate:
                    args.append("--rotate")
                args.extend(["--edits", EDITS, "--test", script, "--out", "initial", "--json"])
                report = json.loads(self.child(root, code, *args))
                self.assertEqual(report, example(method, rotate=rotate).compare())
                self.assertEqual(load(root / "initial" / "report.json"), report)
                if os.name == "posix":
                    self.assertEqual(script.stat().st_mode & 0o777, 0o600)
                output = self.child(root, code, script, "--out", "replay", "--lang", "zh")
                if rotate and method == "first":
                    self.assertIn("order-02 / after / base / SOURCE_MISMATCH", output)
                    self.assertIn("目标键 0/1", output)
                    self.assertNotIn("order-01 / after", output)
                self.assertEqual(load(root / "replay" / "report.json"), report)
