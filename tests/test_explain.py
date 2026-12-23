"""End-to-end CLI checks for saved reports, including the separate release verdict."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from rowprobekit import EXIT, QueryExample, format_brief
from rowprobekit.cli import main
from rowprobekit.query import pickup_fixture


def explain(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        status = main(["explain", *map(str, args)])
    return status, out.getvalue(), err.getvalue()


class ExplainTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "secret-path.json"

    def test_api_and_process_keep_identical_evidence_for_every_verdict(self):
        for method in ("filter", "exact", "unkeyed"):
            with self.subTest(method=method):
                report = QueryExample(pickup_fixture(), method=method, no_match=True).compare()
                original = json.dumps(report).encode()
                self.path.write_bytes(original)
                for lang in ("en", "zh"):
                    status, text, err = explain(self.path, "--lang", lang, "--limit", 1)
                    self.assertEqual(status, EXIT[report["verdict"]])
                    self.assertEqual(text, format_brief(report, language=lang, limit=1))
                    self.assertFalse(err)
                self.assertEqual(original, self.path.read_bytes())
                if method == "filter":
                    self.assertIn("×6", text)
                    self.assertNotIn("absent-03", text)
                    self.assertIn("absent-03", explain(self.path)[1])

    def test_pickup_release_review_receipts_match_the_public_api(self):
        root = Path(__file__).resolve().parents[1]
        for name, document in json.loads((root / "site/pickup-reviews.json").read_bytes()).items():
            with self.subTest(name=name):
                self.path.write_text(json.dumps(document), encoding="utf-8")
                self.assertEqual(
                    explain(self.path), (EXIT[document["verdict"]], format_brief(document), "")
                )

    def test_reject_invalid_inputs_without_echoing_values_or_file_names(self):
        report = QueryExample(pickup_fixture()).compare()
        for value, args in (
            (None, ()),
            (b'{"secret-field": "secret-value"}', ()),
            (b'{"secret-field": "secret-value", "secret-field": 0}', ()),
            (json.dumps({**report, "verdict": "pass"}).encode(), ()),
            (json.dumps(report).encode(), ("--limit", "0")),
            (json.dumps(report).encode(), ("--limit", "21")),
        ):
            if value is not None:
                self.path.write_bytes(value)
            status, text, err = explain(self.path, *args)
            self.assertEqual(status, 2)
            self.assertFalse(text)
            self.assertIn("rowprobekit", err)
            self.assertNotIn("secret", err)


if __name__ == "__main__":
    unittest.main()
