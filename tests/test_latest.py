"""A single latest-record success may be stale, out of scope or unverified."""

import unittest

from rowprobekit import InputError, check_latest


class LatestTests(unittest.TestCase):
    def test_check_both_dimensions_without_returning_inputs(self):
        for alias, source, verdict in (
            ("new", "current", "pass"),
            ("old", "stale", "fail"),
            ("hidden", "outside", "fail"),
            (None, "unknown", "review"),
        ):
            with self.subTest(source=source):
                data = {"amount": 4200, "private": ["do not echo"]}
                result = check_latest(visible=["new", "old"], source=alias, expected=data, reply=data)
                self.assertEqual(result, {"reply": "match", "source": source, "verdict": verdict})

    def test_missing_evidence_cannot_mask_a_confirmed_mismatch(self):
        for alias in ("new", "old", "hidden", None):
            with self.subTest(alias=alias):
                result = check_latest(visible=["new", "old"], source=alias, expected=[1], reply=[True])
                self.assertEqual((result["reply"], result["verdict"]), ("different", "fail"))

    def test_unknown_scope_is_distinct_from_no_allowed_records(self):
        for alias in ("known", None):
            with self.subTest(alias=alias):
                args = {"source": alias, "expected": 1, "reply": 1}
                self.assertEqual(check_latest(**args, visible=None)["verdict"], "review")
                self.assertEqual(check_latest(**args, visible=[])["verdict"], "fail")

    def test_rejects_invalid_aliases_and_ambiguous_order(self):
        for scope, source in (
            (["a", "a"], "a"),
            (["a"], False),
            (["a"], ""),
            (["a"], "name with spaces"),
            (["a", True], None),
            ("a", "a"),
            (["a"] * 65537, None),
        ):
            with self.subTest(source=source), self.assertRaises(InputError):
                check_latest(visible=scope, source=source, expected=1, reply=1)

    def test_never_render_invalid_objects(self):
        class Untrusted:
            def __repr__(self):
                raise AssertionError("Unexpected rendering")

            def __eq__(self, other):
                raise AssertionError("Unexpected equality")

        for item in ("source", "visible", "expected", "reply"):
            args = {"source": "new", "visible": ["new"], "expected": 2, "reply": 2}
            args[item] = Untrusted()
            with self.subTest(item=item), self.assertRaises(InputError):
                check_latest(**args)


if __name__ == "__main__":
    unittest.main()
