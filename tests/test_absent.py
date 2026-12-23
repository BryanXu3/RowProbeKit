"""Authorized requests for absent composite keys, through the real SQLite adapter."""

import io
import json
import runpy
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from rowprobekit import InputError, QueryExample
from rowprobekit.cli import main
from rowprobekit.query import pickup_fixture


def partial_plan():
    # Both flags already occur at the target's zone and number. Number 1 is also a real key.
    return {
        "format": "rowprobekit/keys-v1",
        "match": ["zone", "flag", "number"],
        "project": ["ready"],
        "target": "base",
        "records": {
            "base": {"zone": "A", "flag": False, "number": 0, "ready": True},
            "flagged": {"zone": "A", "flag": True, "number": 0, "ready": True},
            "next": {"zone": "A", "flag": False, "number": 1, "ready": False},
            "zulu": {"zone": "Z", "flag": False, "number": 4, "ready": True},
            "bravo": {"zone": "B", "flag": True, "number": 3, "ready": False},
        },
    }


def absent_calls(example):
    requests = []

    def observe(db, request):
        requests.append(request)
        return example.candidate(db, request)

    events = example.trial.capture("candidate", observe)["events"]
    return [
        (event["probe"], request, event["result"])
        for event, request in zip(events, requests, strict=True)
        if event["probe"].startswith("absent-")
    ]


class AbsentTests(unittest.TestCase):
    def query(self, expected, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["query", *map(str, args)])
        self.assertEqual(code, expected, err.getvalue() or out.getvalue()[:200])
        if expected == 2:
            self.assertEqual(out.getvalue(), "")
            self.assertTrue(err.getvalue())
            return err.getvalue()
        self.assertEqual(err.getvalue(), "")
        return out.getvalue()

    def test_original_positions_skip_real_keys_and_follow_insertion_order(self):
        plan = partial_plan()
        for zone, number in (("Z", 4), ("B", 3)):
            example = QueryExample(plan, method="exact", no_match=True)
            self.assertEqual(example.absent_columns, ("zone", "number"))
            calls = absent_calls(example)
            self.assertEqual(
                [(label, req["where"]) for label, req, _ in calls],
                [
                    ("absent-01", {"zone": zone, "flag": False, "number": 0}),
                    ("absent-03", {"zone": "A", "flag": False, "number": number}),
                ]
                * 2,
            )
            for _, req, result in calls:
                self.assertIs(req["allowed"], True)
                self.assertIs(req["where"]["flag"], False)
                self.assertEqual((result["status"], result["fetch"]["count"]), ("denied", 0))
            plan["records"]["zulu"] = plan["records"].pop("zulu")

    def test_no_variant_is_an_input_error_only_when_requested(self):
        plan = partial_plan()
        del plan["records"]["zulu"], plan["records"]["bravo"]
        self.assertEqual(QueryExample(plan, method="exact").compare()["verdict"], "pass")
        with self.assertRaises(InputError):
            QueryExample(plan, no_match=True)
        folder = Path(self.enterContext(TemporaryDirectory()))
        path, script = folder / "plan.json", folder / "test_private.py"
        path.write_text(json.dumps(plan), encoding="utf-8")
        self.query(2, path, "--no-match", "--test", script, "--json")
        self.assertFalse(script.exists())

    def test_option_type_and_utf8_key_limit(self):
        plan = partial_plan()
        for value in (0, 1, None, "true"):
            with self.subTest(value=value), self.assertRaises(InputError):
                QueryExample(plan, no_match=value)
        target = plan["records"]["base"]
        target["zone"] = "界" * 1000
        key = {field: target[field] for field in plan["match"]}
        size = len(json.dumps(key, ensure_ascii=False, separators=(",", ":")).encode())
        target["zone"] += "x" * (3072 - size)
        self.assertEqual(QueryExample(plan, method="exact", no_match=True).compare()["verdict"], "pass")
        target["zone"] += "x"
        with self.assertRaisesRegex(InputError, "3 KiB"):
            QueryExample(plan, no_match=True)
        self.assertEqual(QueryExample(plan).absent_columns, ())
        donor = partial_plan()
        donor["records"]["zulu"]["zone"] = target["zone"]
        with self.assertRaisesRegex(InputError, "3 KiB"):
            QueryExample(donor, no_match=True)

    def test_omitting_account_can_match_a_row_for_each_missing_key(self):
        plan = pickup_fixture("same_before")
        # Q9 already belongs to the twin. The next distinct ticket is Q7.
        missing = {
            "absent-01": {"site": "south", "account": "acct-a", "ticket": "Q3"},
            "absent-02": {"site": "north", "account": "acct-b", "ticket": "Q3"},
            "absent-03": {"site": "north", "account": "acct-a", "ticket": "Q7"},
        }
        # Independently select by the retained predicates, including changes outside account.
        rows = plan["records"]
        selected = {
            label: [k for k, r in rows.items() if (r["site"], r["ticket"]) == (key["site"], key["ticket"])]
            for label, key in missing.items()
        }
        self.assertEqual(list(selected.values()), [["remote"], ["original"], ["local"]])
        for method in ("first", "filter", "exact"):
            with self.subTest(method=method):
                example = QueryExample(plan, method=method, omit=["account"], no_match=True)
                calls = absent_calls(example)
                self.assertEqual([label for label, _, _ in calls], list(missing) * 2)
                for label, request, result in calls:
                    self.assertEqual(request["where"], missing[label])
                    self.assertIs(request["allowed"], True)
                    keys = [] if method == "exact" else selected[label]
                    expected = {"status": "denied"}
                    if method == "first":
                        expected = {"status": "ok", "data": {"ready": rows[keys[0]]["ready"]}}
                    expected["fetch"] = {"complete": True, "count": len(keys), "keys": keys, "unknown": 0}
                    self.assertEqual(result, expected)

                args = ("--method", method, "--omit", "account", "--json")
                ordinary = json.loads(self.query(0, *args))
                self.assertEqual(ordinary["verdict"], "pass")
                checked = json.loads(self.query(int(method != "exact"), *args, "--no-match"))
                self.assertEqual(checked, example.compare())
                case = checked["cases"][0]
                self.assertEqual(case["before"]["verdict"], "pass")
                worlds = case["after"]["worlds"]
                original = ordinary["cases"][0]["after"]["worlds"]
                self.assertEqual(original[-1]["id"], "revoked")
                self.assertEqual(worlds[: len(original)], original)
                status, count, codes = {
                    "first": ("ok", 1, ["DENIAL_NOT_ENFORCED", "SOURCE_MISMATCH"]),
                    "filter": ("denied", 1, ["SOURCE_MISMATCH"]),
                    "exact": ("denied", 0, []),
                }[method]
                for world, label in zip(worlds[len(original) :], missing, strict=True):
                    self.assertEqual((world["id"], world["codes"]), (label, codes))
                    self.assertIs(world["expect_no_rows"], True)
                    self.assertEqual(
                        [(f["status"], f["count"], f["other"]) for f in world["fetches"]],
                        [(status, count, count)] * 2,
                    )
                    self.assertEqual(
                        case["output_delta"][label], "changed" if method == "first" else "same"
                    )

    def test_partial_cli_summary_and_generated_test_replay_with_presence(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        path, script = folder / "keys.json", folder / "test_private.py"
        plan = partial_plan()
        plan["records"]["zulu"]["zone"] = "PRIVATE-界@@NO_MATCH@@"
        path.write_text(json.dumps(plan), encoding="utf-8")
        args = (path, "--no-match", "--presence", "--omit", "number")
        text = self.query(1, *args, "--test", script)
        self.assertIn("2/3", text)
        self.assertIn("absent-01, absent-03", text)
        raw = self.query(1, *args, "--json")
        self.assertNotIn("PRIVATE-", text + raw)
        report = json.loads(raw)
        generated = runpy.run_path(str(script))
        self.assertEqual(generated["FIXTURE"]["records"], plan["records"])
        self.assertEqual(generated["run"](), report)
        self.assertIn("alone", report["cases"][0]["output_delta"])
        self.query(0, path, "--no-match", "--presence", "--keep-all")
