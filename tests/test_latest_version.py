"""The identity of a row need not identify an edition of that row."""

import unittest

from rowprobekit import InputError, check_latest, check_latest_version


class LatestVersionTests(unittest.TestCase):
    def check(self, **changes):
        args = {
            "visible": ["B", "A"],
            "source": "B",
            "expected": {"private": 4200},
            "reply": {"private": 4200},
            "expected_version": 3,
            "source_version": 1,
        }
        return check_latest_version(**{**args, **changes})

    def test_unchanged_record_and_bytes_are_a_distinct_contract(self):
        record = check_latest(visible=["B", "A"], source="B", expected=4200, reply=4200)
        self.assertEqual(record["verdict"], "pass")
        self.assertEqual(
            self.check(),
            {"reply": "match", "source": "current", "version": "different", "verdict": "fail"},
        )

    def test_version_scope_and_redaction(self):
        for token in ("opaque_revision", 0, 9007199254740991):
            with self.subTest(token=token):
                self.assertEqual(
                    self.check(source_version=token, expected_version=token),
                    {"reply": "match", "source": "current", "version": "match", "verdict": "pass"},
                )
        self.assertEqual(self.check(source_version="v3")["version"], "different")

    def test_dangling_tokens_cannot_identify_a_source(self):
        for name in ("expected_version", "source_version", "source", "visible"):
            with self.subTest(name=name):
                result = self.check(**{name: None})
                self.assertEqual((result["verdict"], result["version"]), ("review", "unknown"))
                self.assertEqual(self.check(reply=4200, **{name: None})["verdict"], "fail")

    def test_never_compare_versions_across_records(self):
        for source, visible in (("A", ["B", "A"]), ("C", ["B"]), (None, [])):
            for token in (1, 3, None):
                result = self.check(visible=visible, source=source, source_version=token)
                self.assertEqual((result["verdict"], result["version"]), ("fail", "unrelated"))

    def test_invalid_version_and_reply_inputs(self):
        class Untrusted:
            def __eq__(self, other):
                raise AssertionError("Compared a user object")

        for name in ("expected_version", "source_version"):
            for item in (True, False, 1.0, -1, 2**53, "", "x" * 49, ["v1"], Untrusted()):
                with self.subTest(name=name), self.assertRaises(InputError):
                    self.check(**{name: item})
        with self.assertRaises(InputError):
            self.check(visible=["B", "B"])
        self.assertEqual(self.check(expected=1, reply=True, source_version=3)["verdict"], "fail")
