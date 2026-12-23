"""Exercise the release starter and file-based gates using only the installed package."""

import hashlib
import json
import os
import re
import runpy
import stat
import sys
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from xml.etree import ElementTree

from rowprobekit.cli import main

PRIVATE = "PRIVATE_VALUE_8932"
VERDICTS = {0: "pass", 1: "fail", 3: "review"}


def read_json(path):
    return json.loads(path.read_bytes())


def snapshot(directory):
    return {path.name: path.read_bytes() for path in directory.iterdir()}


class CommandCase(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(prefix="release cli ")))
        self.out = self.root / "evidence"

    def execute(self, expected, *args):
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main(list(map(str, args)))
        output, error = stdout.getvalue(), stderr.getvalue()
        self.assertNotIn(PRIVATE, output + error)
        self.assertEqual(code, expected, error)
        if code == 2:
            self.assertEqual(output, "")
            self.assertTrue(error.startswith("rowprobekit: "), error)
            return error
        self.assertEqual(error, "")
        return output

    def check_files(self, directory, status, names, tests):
        files = snapshot(directory)
        self.assertEqual(set(files), names)
        for name, data in files.items():
            self.assertNotIn(PRIVATE.encode(), data)
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE((directory / name).stat().st_mode), 0o600)
        suite = ElementTree.fromstring(files["junit.xml"])
        self.assertEqual(suite.get("tests"), str(tests))
        self.assertEqual(len(suite.findall("testcase")), tests)
        for tag, code in (("failure", 1), ("error", 3)):
            self.assertEqual(suite.get(tag + "s"), str(int(status == code)))
            self.assertEqual(len(suite.findall(f"testcase/{tag}")), int(status == code))
        page = files["index.html"].decode()
        embedded = re.search(r'<script\b[^>]*\bid="data"[^>]*>(.*?)</script>', page, re.S)
        self.assertIsNotNone(embedded)
        return suite, json.loads(embedded[1])["desk"]


class ReleaseCLI(CommandCase):
    def generate(self):
        with patch.object(sys, "argv", [str(self.script)]), redirect_stdout(StringIO()):
            runpy.run_path(str(self.script), run_name="__main__")

    def setUp(self):
        super().setUp()
        self.starter = self.root / "my release"
        self.execute(0, "init", "--release", "--out", self.starter)
        self.script = self.starter / "generate.py"
        self.generate()
        self.inputs = self.starter / "inputs"
        self.baseline = (self.inputs / "contract.json", self.inputs / "accepted.json")
        self.lock = self.root / "protected" / "approval.json"
        self.pin = ("pin", *self.baseline, self.inputs / "accepted.surface.json", "--out", self.lock)
        message = self.execute(0, *self.pin)
        canonical = json.dumps(
            read_json(self.lock), sort_keys=True, separators=(",", ":"), ensure_ascii=False
        )
        self.digest = hashlib.sha256(canonical.encode()).hexdigest()
        self.assertIn(self.digest, message)

    def review(self, expected, build, *args):
        return self.execute(
            expected,
            "review",
            *self.baseline,
            self.inputs / f"{build}.json",
            "--surface",
            self.inputs / f"{build}.surface.json",
            "--lock",
            self.lock,
            *args,
        )

    def test_starter_decisions_and_verified_artifacts(self):
        for build, status, behavior, affected, reason in (
            ("proposed", 1, "fail", "ticket_state", "BEHAVIOR_FAILED"),
            ("expanded", 1, "pass", "callback", "GRANT_ADDED"),
            ("renamed", 3, "pass", "callback", "DEFINITION_CHANGED"),
            ("gap", 3, "review", "callback", "EVIDENCE_INCOMPLETE"),
            ("fixed", 0, "pass", None, None),
        ):
            with self.subTest(build=build):
                out = self.root / build
                trust = ("--expect-lock", self.digest)
                result = self.review(status, build, *trust, "--out", out, "--json")
                receipt = out / "review.json"
                report = read_json(receipt)
                self.assertEqual(json.loads(result), report)
                self.assertEqual(report["approval_sha256"], self.digest)
                self.assertEqual(report["verdict"], VERDICTS[status])
                self.assertEqual(report["behavior"]["verdict"], behavior)
                suite, desk = self.check_files(
                    out, status, {"review.json", "summary.md", "junit.xml", "index.html"}, 2
                )
                self.assertEqual(desk["review"], report)
                summary = (out / "summary.md").read_text(encoding="utf-8")
                self.assertTrue(summary.startswith("# " + VERDICTS[status].upper()))
                self.assertIn(self.digest, summary)
                verified = self.review(status, build, *trust, "--verify", receipt)
                self.assertIn("matches a fresh evaluation", verified)
                tools = {tool["id"]: tool for tool in report["tools"]}
                self.assertEqual(set(tools), {"callback", "ticket_state"})
                for name, tool in tools.items():
                    case = suite.find(f"testcase[@name='{name}']")
                    self.assertIsNotNone(case)
                    if name == affected:
                        self.assertEqual(tool["verdict"], VERDICTS[status])
                        self.assertEqual(tool["codes"], [reason])
                        self.assertIn(reason, case[0].text)
                        self.assertIn(reason, summary)
                        self.assertIn(reason, verified)
                    else:
                        self.assertEqual((tool["verdict"], tool["codes"]), ("pass", []))
                        self.assertEqual(len(case), 0)

    def test_verify_recomputes_after_a_single_grant_change(self):
        self.review(0, "fixed", "--out", self.out)
        receipt = self.out / "review.json"
        receipt.write_text(json.dumps(read_json(receipt), sort_keys=True), encoding="utf-8")
        result = self.review(0, "fixed", "--verify", receipt, "--json")
        self.assertEqual(json.loads(result), read_json(receipt))
        surface = self.inputs / "fixed.surface.json"
        value = read_json(surface)
        grants = value["tools"][1]["grants"]
        grants.append(dict(grants[0], region="west"))
        surface.write_text(json.dumps(value), encoding="utf-8")
        stale = self.root / "stale"
        error = self.review(2, "fixed", "--verify", receipt, "--out", stale, "--json")
        self.assertIn("differs", error)
        self.assertFalse(stale.exists())
        rerun = json.loads(self.review(1, "fixed", "--json"))
        self.assertEqual(rerun["behavior"], read_json(receipt)["behavior"])
        self.assertEqual(rerun["verdict"], "fail")

    def test_verify_checks_capture_identity_even_when_the_verdict_is_unchanged(self):
        self.review(0, "fixed", "--out", self.out)
        receipt = self.out / "review.json"
        capture = self.inputs / "fixed.json"
        data = read_json(capture)
        data["events"].reverse()
        capture.write_text(json.dumps(data), encoding="utf-8")
        rerun = json.loads(self.review(0, "fixed", "--json"))
        self.assertEqual(rerun["behavior"], read_json(receipt)["behavior"])
        self.assertIn("differs", self.review(2, "fixed", "--verify", receipt))

    def test_changed_lock_and_edited_receipt_are_rejected(self):
        self.review(1, "expanded", "--out", self.out)
        receipt = self.out / "review.json"
        edited = read_json(receipt)
        edited["verdict"] = "pass"
        receipt.write_text(json.dumps(edited), encoding="utf-8")
        self.assertIn("differs", self.review(2, "expanded", "--verify", receipt))
        # Replace the approval with one that already allows the candidate's additional grant.
        replacement = read_json(self.lock)
        replacement["tools"] = edited["candidate"]["tools"]
        self.lock.write_text(json.dumps(replacement), encoding="utf-8")
        self.review(0, "expanded")
        for digest in (self.digest, PRIVATE):
            self.review(2, "expanded", "--expect-lock", digest, "--out", self.root / "untrusted")
            self.assertFalse((self.root / "untrusted").exists())

    def test_invalid_private_inputs_are_not_echoed_or_published(self):
        for name in ("fixed.json", "fixed.surface.json", "accepted.json", "contract.json"):
            with self.subTest(name=name):
                path = self.inputs / name
                original = path.read_bytes()
                path.write_text(json.dumps({"private": PRIVATE}), encoding="utf-8")
                self.review(2, "fixed", "--out", self.out, "--json")
                self.assertFalse(self.out.exists())
                path.write_bytes(original)
        coverage = self.inputs / "coverage.json"
        coverage.write_text('{"private":"' + PRIVATE, encoding="utf-8")
        command = ("pin", *self.baseline, self.inputs / "accepted.surface.json", "--out", self.out)
        self.assertIn("coverage", self.execute(2, *command, "--coverage", coverage))
        self.assertFalse(self.out.exists())
        bad = self.inputs / "accepted.surface.json"
        bad.write_text('{"incomplete":"' + PRIVATE, encoding="utf-8")
        self.assertIn("surface", self.execute(2, *command))
        self.assertFalse(self.out.exists())

    def test_valid_observations_and_tool_descriptions_stay_out_of_evidence(self):
        surface = self.inputs / "fixed.surface.json"
        inventory = read_json(surface)
        inventory["tools"][0]["definition"]["description"] = PRIVATE
        surface.write_text(json.dumps(inventory), encoding="utf-8")
        capture = self.inputs / "fixed.json"
        data = read_json(capture)
        for event in data["events"]:
            if event["case"] == "desk-stage" and event["probe"] == "base":
                event["result"]["data"]["stage"] = PRIVATE
        capture.write_text(json.dumps(data), encoding="utf-8")
        status = self.review(1, "fixed", "--out", self.out)
        self.assertIn("DEFINITION_CHANGED", status)
        self.assertIn("BEHAVIOR_FAILED", status)
        self.check_files(self.out, 1, {"review.json", "summary.md", "junit.xml", "index.html"}, 2)

    def test_starter_inputs_approval_and_reviews_are_never_replaced(self):
        script = self.script.read_bytes()
        self.execute(2, "init", "--release", "--out", self.starter)
        self.assertEqual(self.script.read_bytes(), script)
        inputs = snapshot(self.inputs)
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as caught:
            self.generate()
        self.assertEqual(caught.exception.code, 2)
        self.assertEqual(snapshot(self.inputs), inputs)
        approved = self.lock.read_bytes()
        self.execute(2, *self.pin)
        self.assertEqual(self.lock.read_bytes(), approved)
        self.review(0, "fixed", "--out", self.out)
        before = snapshot(self.out)
        self.review(2, "proposed", "--out", self.out)
        self.assertEqual(snapshot(self.out), before)


class AccessCLI(CommandCase):
    HEADER = "role,system,feature,field,action,region\n"
    FIRST = "support,desk,ticket,stage,read,east\n"
    SECOND = "audit,desk,ticket,tail,read,west\n"
    NEW = "audit,desk,ticket,stage,read,west\n"

    def setUp(self):
        super().setUp()
        self.approved = self.root / "approved.csv"
        self.candidate = self.root / "candidate.csv"
        self.approved.write_bytes((self.HEADER + self.FIRST + self.SECOND).encode())
        self.access = ("access", self.approved, self.candidate)

    def test_access_exit_codes_and_exact_csv_diffs(self):
        for status, rows, added, removed in (
            (0, self.SECOND + self.FIRST, "", ""),
            (3, self.FIRST, "", self.SECOND),
            (1, self.FIRST + self.NEW, self.NEW, self.SECOND),
        ):
            with self.subTest(status=status):
                self.candidate.write_bytes((self.HEADER + rows).encode())
                out = self.root / VERDICTS[status]
                result = json.loads(self.execute(status, *self.access, "--json", "--out", out))
                self.assertEqual(result["verdict"], VERDICTS[status])
                self.assertEqual(result, read_json(out / "access.json"))
                self.assertEqual(result["recombined"], result["added"])
                suite, desk = self.check_files(
                    out, status, {"access.json", "added.csv", "removed.csv", "index.html", "junit.xml"}, 1
                )
                self.assertEqual(len(desk["access"]["approved"]), 2)
                self.assertEqual(len(desk["access"]["candidate"]), result["candidate"])
                for file, change in (("added.csv", added), ("removed.csv", removed)):
                    self.assertEqual((out / file).read_bytes(), (self.HEADER + change).encode())
                if status == 1:
                    self.assertIn("GRANT_ADDED", suite.findtext("testcase/failure"))
                    self.assertIn("1 recombined", self.execute(1, *self.access))
                before = snapshot(out)
                self.execute(2, *self.access, "--out", out)
                self.assertEqual(snapshot(out), before)

    def test_missing_and_malformed_grant_lists_are_private(self):
        self.execute(2, *self.access, "--json", "--out", self.out)
        self.candidate.write_bytes((self.HEADER + self.FIRST.replace("east", "=" + PRIVATE)).encode())
        for left, right in ((self.approved, self.candidate), (self.candidate, self.approved)):
            self.execute(2, "access", left, right, "--json", "--out", self.out)
            self.assertFalse(self.out.exists())
