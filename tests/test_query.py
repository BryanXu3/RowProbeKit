"""Exercise the SQLite workbench, its CLI and the generated private tests."""

import io
import json
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

import rowprobekit
from rowprobekit import InputError, QueryExample
from rowprobekit.cli import main
from rowprobekit.query import pickup_fixture


def fixture():
    literal = "PRIVATE-zone 北区🌱 \"' \n\\ @@METHOD@@ @@PRESENCE@@ @@FIXTURE@@"
    return {
        "format": "rowprobekit/keys-v1",
        "match": ["zone", "number"],
        "unique": [["number"]],
        "project": ["label"],
        "target": "PrivateTarget",
        "records": {
            "PrivateTwin": {"zone": literal, "number": 1, "label": "PRIVATE-value"},
            "PrivateTarget": {"zone": literal, "number": 0, "label": "PRIVATE-value"},
            "PrivateAway": {"zone": "elsewhere", "number": 2, "label": "edited"},
        },
        "omit": ["number"],
    }


def worlds(report):
    return {w["id"]: w for w in report["cases"][0]["after"]["worlds"]}


class QueryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root / "keys.json"

    def cli(self, status, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = main(list(map(str, args)))
            except SystemExit as exc:  # argparse rejects incompatible flags before main returns.
                code = exc.code
        self.assertEqual(code, status, err.getvalue() or out.getvalue()[:200])
        if status == 2:
            self.assertTrue(err.getvalue())
            self.assertEqual(out.getvalue(), "")
        else:
            self.assertEqual(err.getvalue(), "")
        self.assert_redacted(out.getvalue() + err.getvalue())
        return out.getvalue()

    def assert_redacted(self, text):
        for marker in ("PRIVATE-", "PrivateTarget", "PrivateTwin", "PrivateAway", "unused_field"):
            self.assertNotIn(marker, text)

    def query(self, status, *args):
        report = json.loads(self.cli(status, "query", *args, "--json"))
        self.assertEqual(report["verdict"], {0: "pass", 1: "fail", 3: "review"}[status])
        self.assertEqual(report["cases"][0]["before"]["verdict"], "pass")
        return report

    def test_empty_override_matches_saved_keep_all_and_cli_without_ignoring_bad_plans(self):
        expected = QueryExample({**fixture(), "omit": []})
        for saved in (fixture(), {k: v for k, v in fixture().items() if k != "omit"}):
            with self.subTest(saved="omit" in saved):
                self.path.write_text(json.dumps(saved))
                direct = QueryExample(saved, omit=[])
                self.assertEqual(direct.fixture, expected.fixture)
                self.assertEqual(direct.test_script(), expected.test_script())
                self.assertEqual(direct.compare(), self.query(0, self.path, "--keep-all"))
                self.assertEqual(saved, json.loads(self.path.read_bytes()))
        for bad in (None, ["bad"], ["zone", "zone"]):
            plan = {**fixture(), "omit": bad}
            with self.assertRaises(InputError):
                QueryExample(plan, omit=[])
            self.path.write_text(json.dumps(plan))
            self.cli(2, "query", self.path, "--keep-all")

    def test_order_and_equal_answers_distinguish_first_filter_and_exact(self):
        for sample in ("original", "same_after", "same_before", "changed_before"):
            with self.subTest(sample=sample):
                options = ("--sample", sample, "--method")
                first_wrong = sample in ("same_before", "changed_before")
                first = worlds(self.query(int(first_wrong), *options, "first"))
                self.assertEqual(first["base"]["fetches"][0]["other"], int(first_wrong))
                if sample == "same_before":
                    self.assertEqual(first["base"]["codes"], ["SOURCE_MISMATCH"])
                    self.assertIn("INVARIANT_CHANGED", first["other-01"]["codes"])
                    self.assertIn("RESPONSIVE_STUCK", first["target"]["codes"])
                if sample == "changed_before":
                    self.assertIn("VALUE_MISMATCH", first["base"]["codes"])
                extra = int(sample != "original")
                filtered = self.query(extra, *options, "filter")
                self.assertEqual(set(filtered["cases"][0]["output_delta"].values()), {"same"})
                self.assertEqual(worlds(filtered)["base"]["fetches"][0]["count"], 1 + extra)
                exact = worlds(self.query(0, *options, "exact"))
                self.assertEqual(exact["base"]["fetches"][0]["count"], 1)
                self.assertEqual(exact["revoked"]["fetches"][0]["count"], 0)

    def test_unkeyed_late_and_presence_probe_different_failures(self):
        unknown = worlds(self.query(3, "--method", "unkeyed"))["base"]
        self.assertEqual(unknown["codes"], ["SOURCE_MISSING"])
        self.assertEqual(unknown["fetches"][0]["unknown"], 1)
        late = worlds(self.query(1, "--method", "late"))["revoked"]
        self.assertEqual((late["status"], late["codes"]), ("denied", ["SOURCE_MISMATCH"]))
        self.assertEqual(late["fetches"][0]["count"], 1)
        self.assertNotIn("alone", worlds(self.query(0, "--method", "companion")))
        checked = worlds(self.query(1, "--method", "companion", "--presence"))
        failures = {k: w["codes"] for k, w in checked.items() if w["codes"]}
        self.assertEqual(failures, dict.fromkeys(["without-01", "alone"], ["UNEXPECTED_DENIAL"]))
        self.query(0, "--method", "exact", "--presence")

    def test_saved_empty_default_and_overridden_omissions(self):
        plan = fixture()
        for saved, count in ((["number"], 2), (["zone"], 1), ([], 1), (None, 2)):
            with self.subTest(saved=saved):
                if saved is None:
                    del plan["omit"]
                else:
                    plan["omit"] = saved
                self.path.write_text(json.dumps(plan), encoding="utf-8")
                base = worlds(self.query(count - 1, self.path))["base"]
                self.assertEqual(base["fetches"][0]["count"], count)
                self.query(0, self.path, "--omit", "zone")
                all_rows = self.query(1, self.path, "--omit", "number", "zone")
                self.assertEqual(worlds(all_rows)["base"]["fetches"][0]["count"], 3)

    def child(self, status, *args):
        # Reuse the installed wheel under -I, or resolve a relative source PYTHONPATH before changing cwd.
        flags = ["-I"] if sys.flags.isolated else []
        package_root = Path(rowprobekit.__file__).resolve().parent.parent
        run = subprocess.run(
            [sys.executable, *flags, "-B", *args],
            cwd=self.root,
            env={**os.environ, "PYTHONPATH": str(package_root)},
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        output = run.stdout + run.stderr
        self.assertEqual(run.returncode, status, output)
        self.assert_redacted(output)
        return output

    def check_generated(self, script, status, report):
        if os.name == "posix":
            self.assertEqual(script.stat().st_mode & 0o777, 0o600)
        unit = self.child(
            int(status != 0), "-m", "unittest", "discover", "-s", script.parent, "-p", script.name
        )
        self.assertIn("Ran 1 test", unit)
        out = script.with_suffix(".report")
        direct = self.child(status, script, "--out", out)
        self.assertEqual(json.loads((out / "report.json").read_bytes()), report)
        for finding in report["cases"][0]["after"]["findings"]:
            issue = f"after / {finding['probe']} / {finding['code']}"
            self.assertIn(issue, unit)
            self.assertIn(issue, direct)

    def test_domain_edits_are_private_and_markers_in_both_inputs_are_literal(self):
        plan = fixture()
        plan["records"]["PrivateTarget"]["label"] += " @@EDITS@@ @@ROTATE@@"
        changes = {
            alias: {"label": 'PRIVATE-"🌿@@FIXTURE@@\n@@ROTATE@@ \\ @@EDITS@@'} for alias in plan["records"]
        }
        self.path.write_text(json.dumps(plan), encoding="utf-8")
        extra = self.root / "changes.json"
        extra.write_text(json.dumps(changes), encoding="utf-8")
        script = self.root / "test_example.py"
        out = self.root / "evidence"
        fixture_test = QueryExample(plan, method="exact", edits=changes, rotate=True)
        report = self.query(
            0, self.path, "--edits", extra, "--rotate", "--method", "exact", "--test", script, "--out", out
        )
        changes.clear()
        self.assertEqual(report, fixture_test.compare())
        self.assertEqual(script.read_text(encoding="utf-8"), fixture_test.test_script())
        self.assertNotIn("@@FIXTURE@@", (out / "report.json").read_text())
        self.check_generated(script, 0, report)

    def test_domain_edits_must_be_complete_typed_and_outside_the_report(self):
        plan = fixture()
        self.path.write_text(json.dumps(plan))
        valid = {key: {"label": "closed"} for key in plan["records"]}
        extra = self.root / "changes.json"
        extra.write_text(json.dumps(valid))
        self.cli(2, "query", self.path, "--out", self.root, "--edits", extra)
        self.assertEqual(json.loads(extra.read_text()), valid)
        for bad in (
            {},
            False,
            [],
            {**valid, "excess": {"label": "open"}},
            *(
                {**valid, "PrivateTarget": value}
                for value in (
                    None,
                    "value",
                    {},
                    {"number": 4},
                    {"label": None},
                    {"label": 1},
                    {"label": "PRIVATE-value"},
                    {"label": "abc", "zone": 2},
                    {"label": "x" * 12288},
                )
            ),
        ):
            with self.subTest(kind=type(bad)), self.assertRaises(InputError):
                QueryExample(plan, edits=bad)
            extra.write_text(json.dumps(bad))
            self.cli(2, "query", self.path, "--edits", extra)

    def test_init_deliberate_failure_and_one_line_repair(self):
        folder = self.root / "new project"
        self.assertIn("exact", self.cli(0, "init", "--sqlite", "--out", folder))
        script = folder / "test_rowprobe_sqlite.py"
        self.check_generated(script, 1, self.query(1))
        source = script.read_text(encoding="utf-8")
        script.write_text(source.replace('METHOD = "filter"', 'METHOD = "exact"'), encoding="utf-8")
        self.cli(2, "init", "--sqlite", "--out", folder)
        self.check_generated(script, 0, self.query(0, "--method", "exact"))

    def test_only_selected_data_reaches_private_tests_and_no_values_reach_reports(self):
        plan = fixture()
        expected = QueryExample(plan, method="first", presence=True).compare()
        plan["omit"] = ["zone"]
        plan["records"]["PrivateTarget"]["unused_field"] = "PRIVATE-hidden" + "界" * 5000
        self.path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(QueryExample(plan, omit=["number"]).fixture, fixture())
        args = (self.path, "--omit", "number", "--presence", "--method")
        self.assertIn("INVARIANT_CHANGED", self.cli(1, "query", *args, "first"))
        for method, code in (("first", 1), ("late", 1), ("unkeyed", 3), ("companion", 1)):
            with self.subTest(method=method):
                script = self.root / f"test_{method}.py"
                out = self.root / method
                report = self.query(code, *args, method, "--test", script, "--out", out)
                if method == "first":
                    self.assertEqual(report, expected)
                private = script.read_text(encoding="utf-8")
                self.assertIn("PRIVATE-value", private)
                self.assertNotIn("unused_field", private)
                self.assertNotIn("PRIVATE-hidden", private)
                self.assertEqual(json.loads((out / "report.json").read_bytes()), report)
                for name in ("index.html", "report.json", "junit.xml"):
                    self.assert_redacted((out / name).read_text(encoding="utf-8"))
                self.check_generated(script, code, report)

    def test_generated_command_distinguishes_bad_setup_from_a_failed_check(self):
        script = self.root / "test_private.py"
        text = QueryExample(fixture(), method="exact").test_script()
        script.write_text(text.replace("EDITS = None", "EDITS = {}"))
        self.assertIn("Edit each record", self.child(2, script))
        script.write_text(
            text.replace("where = request", 'raise ValueError("PRIVATE-value")\n    where = request')
        )
        self.assertIn("candidate / lookup / base / attempt 1", self.child(2, script))
        script.write_text(text)
        target = self.root / "report"
        target.mkdir()
        (target / "index.html").write_text("PRIVATE-value")
        failure = self.child(2, script, "--out", target)
        self.assertNotIn("Traceback", failure)
        self.assertIn("do not match", failure)
        self.assertEqual((target / "index.html").read_text(), "PRIVATE-value")
        self.assertFalse((target / "report.json").exists())
        self.assertIn("private test outside", self.child(2, script, "--out", self.root))
        (target / "index.html").unlink()
        (target / "note.md").write_text("PRIVATE-value")
        self.child(0, script, "--out", target)
        self.assertEqual((target / "note.md").read_text(), "PRIVATE-value")

    def test_check_only_targets_the_named_file_without_creating_reports(self):
        for method, status in (("exact", 0), ("first", 1), ("unkeyed", 3)):
            folder = self.root / method
            folder.mkdir()
            script = folder / "test lookup.py"
            sample = QueryExample(fixture(), method=method, rotate=True)
            script.write_text(sample.test_script(), encoding="utf-8")
            output = self.child(status, script, "--check-only", "--lang", "zh")
            self.assertIn("候选用例通过", output)
            if method == "first":
                self.assertIn("order-01", output)
            self.child(2, script, "--check-only", "--out", "unused")
            self.assertEqual(list(folder.iterdir()), [script])
            self.assertFalse((self.root / "unused").exists())
            self.assertFalse((self.root / "rowprobe-sqlite").exists())

    def test_output_paths_and_failed_report_do_not_clobber_or_leave_private_files(self):
        script = self.root / "private.py"
        self.path.write_text(json.dumps(fixture()), encoding="utf-8")
        self.cli(2, "query", self.path, "--sample", "original")
        self.cli(2, "query", self.path, "--out", self.root)
        self.cli(2, "query", "--test", script, "--out", self.root)
        self.assertFalse(script.exists())
        self.cli(2, "query", "--test", self.root / "private.txt")
        report = self.root / "existing"
        report.mkdir()
        page = report / "index.html"
        page.write_bytes(b"keep this page")
        self.cli(2, "query", "--test", script, "--out", report)
        self.assertEqual(page.read_bytes(), b"keep this page")
        self.assertFalse(script.exists())
        self.cli(1, "query", "--test", script)
        original = script.read_bytes()
        self.cli(2, "query", "--test", script, "--method", "exact")
        self.assertEqual(script.read_bytes(), original)

    def test_types_and_record_and_byte_limits(self):
        for value in (True, False, 0, -10, "edited", ""):
            with self.subTest(value=value):
                plan = fixture()
                for row in plan["records"].values():
                    row["label"] = value
                example = QueryExample(plan, method="exact")
                self.assertEqual(example.compare()["verdict"], "pass")
        plan = fixture()
        plan["records"] = {f"r{i}": {"zone": True, "number": i, "label": 0} for i in range(31)}
        plan["target"] = "r0"
        self.assertEqual(len(QueryExample(plan).fixture["records"]), 31)
        plan["records"]["extra"] = {"zone": False, "number": 31, "label": 0}
        with self.assertRaises(InputError):
            QueryExample(plan)
        plan["records"] = {"r0": plan["records"]["r0"]}
        with self.assertRaises(InputError):
            QueryExample(plan)
        plan = fixture()
        plan["records"]["PrivateTarget"]["label"] = "界" * 4096
        with self.assertRaisesRegex(InputError, "12 KiB"):
            QueryExample(plan)

    def test_invalid_columns_and_inputs(self):
        for field in ("row_key", "RowID", "oid", "bad-name", "ZONE"):
            plan = fixture()
            plan["project"] = [field]
            for row in plan["records"].values():
                row[field] = row.pop("label")
            with self.subTest(field=field), self.assertRaises(InputError):
                QueryExample(plan)
        for column, value in (("zone", 0), ("number", False), ("label", None), ("label", [])):
            plan = fixture()
            plan["records"]["PrivateTarget"][column] = value
            with self.subTest(column=column, value=value), self.assertRaises(InputError):
                QueryExample(plan)
        for changes in ({"project": ["zone"]}, {"project": ["label", "number"]}, {"omit": ["unknown"]}):
            with self.subTest(changes=changes), self.assertRaises(InputError):
                QueryExample({**fixture(), **changes}, omit=["zone"])
        with self.assertRaises(InputError):
            pickup_fixture("unknown")
        for options in ({"presence": 1}, {"method": "invalid"}, {"omit": ["label"]}):
            with self.subTest(options=options), self.assertRaises(InputError):
                QueryExample(fixture(), **options)
        plan = fixture()
        del plan["records"]["PrivateAway"]["label"]
        self.path.write_text(json.dumps(plan), encoding="utf-8")
        self.cli(2, "query", self.path)
        self.cli(2, "query", "--omit", "missing")
        self.cli(2, "init", "--sqlite", "--release", "--out", self.root)
        self.path.write_bytes(b'{"incomplete":"PRIVATE-hidden"')
        self.cli(2, "query", self.path)
