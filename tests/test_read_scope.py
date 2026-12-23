"""Two reads of one object or a page, with an independent fetch observer."""

import json
import unittest
from itertools import product

from rowprobekit import InputError, denied, observed, ok, unavailable
from rowprobekit.read_scope import check_read_scope
from rowprobekit.spec import MAX_FETCHES

A, B, C, OUTSIDE = "private-a", "private-b", "private-c", "private-outside"


def read(rows, **kwargs):
    return observed(ok({"private-data": "private-reply"}), rows, **kwargs)


class ReadScopeTests(unittest.TestCase):
    def test_page_and_single_lookup_have_different_limits(self):
        # Allowed prefetch may vary between calls. The payload is opaque.
        pair = [read([B, A, B, A]), observed(ok({"other": object()}), [A])]
        page = check_read_scope(pair, required=[A], allowed=[A, B, C])
        self.assertEqual((page["verdict"], page["codes"]), ("pass", []))
        self.assertEqual((page["required"], page["allowed"]), (1, 3))
        self.assertEqual(
            page["attempts"][0],
            {
                "status": "ok",
                "count": 4,
                "unknown": 0,
                "matched": 1,
                "optional": 1,
                "other": 0,
                "complete": True,
            },
        )
        self.assertEqual(page["attempts"][1]["optional"], 0)
        single = check_read_scope(pair, required=[A])
        self.assertEqual((single["verdict"], single["codes"]), ("fail", ["OUT_OF_SCOPE"]))
        self.assertEqual(single["attempts"][0]["other"], 1)
        self.assertNotIn("private-", json.dumps([page, single]))

    def test_neither_repeats_nor_optional_rows_fill_required_slots(self):
        good = read([A, B])
        for rows, expected in (
            ([B, A, A, C], "pass"),
            ([A, A, C], "fail"),
            ([C, C, None], "fail"),
            ([A, C, None], "review"),
            ([A, B, None], "review"),
        ):
            with self.subTest(rows=rows):
                report = check_read_scope([read(rows), good], required=[A, B], allowed=[A, B, C])
                self.assertEqual(report["verdict"], expected)
                self.assertEqual("REQUIRED_MISSING" in report["codes"], expected == "fail")
        split = check_read_scope([read([A]), read([B])], required=[A, B])
        self.assertEqual(split["codes"], ["REQUIRED_MISSING"])

    def test_either_attempt_can_prove_a_violation(self):
        allowed = [
            (read([A]), "pass"),
            (None, "review"),
            (ok({}), "review"),
            (read([], complete=False), "review"),
            (observed(unavailable(), []), "review"),
            (read([]), "fail"),
            (denied(), "fail"),
            (observed(unavailable(), [OUTSIDE], complete=False), "fail"),
        ]
        refused = [
            (observed(denied(), []), "pass"),
            (None, "review"),
            (denied(), "review"),
            (unavailable(), "review"),
            (observed(denied(), [], complete=False), "review"),
            (ok({}), "fail"),
            (observed(unavailable(), [None]), "fail"),
            (observed(denied(), [A], complete=False), "fail"),
        ]
        for deny, options in ((False, allowed), (True, refused)):
            for (first, left), (second, right) in product(options, repeat=2):
                with self.subTest(deny=deny, first=first, second=second):
                    report = check_read_scope([first, second], required=[] if deny else [A], deny=deny)
                    self.assertEqual(
                        report["verdict"], next(v for v in ("fail", "review", "pass") if v in (left, right))
                    )
                    self.assertNotIn("private-", json.dumps(report))

    def test_missing_call_missing_observer_and_observed_empty_are_distinct(self):
        missing = check_read_scope([None, ok({})], required=[])
        self.assertEqual(missing["attempts"], [None, {"status": "ok"}])
        self.assertEqual(missing["codes"], ["FETCH_MISSING", "MISSING_CALL"])
        self.assertEqual(check_read_scope([read([]), read([])], required=[])["verdict"], "pass")
        self.assertEqual(check_read_scope([read([None]), read([])], required=[])["verdict"], "fail")
        report = check_read_scope(
            [read([], complete=False), observed(unavailable(), [OUTSIDE])], required=[A]
        )
        self.assertEqual(report["codes"], ["FETCH_INCOMPLETE", "OUT_OF_SCOPE", "UNAVAILABLE"])

    def test_strict_policy_and_limits(self):
        aliases = [f"private-{index}" for index in range(MAX_FETCHES)]
        full = read(aliases)
        self.assertEqual(check_read_scope([full, full], required=aliases)["verdict"], "pass")
        too_many = [*aliases, OUTSIDE]
        for policy in (
            {"required": (A,)},
            {"required": [A, A]},
            {"required": [False]},
            {"required": ["private bad"]},
            {"required": too_many},
            {"required": [], "allowed": too_many},
            {"required": [A], "allowed": [B]},
            {"required": [], "allowed": [A, A]},
            {"required": [], "allowed": "private-bad"},
            {"required": [], "deny": 1},
            {"required": [A], "deny": True},
            {"required": [], "allowed": [A], "deny": True},
        ):
            with self.assertRaises(InputError) as caught:
                check_read_scope([None, None], **policy)
            self.assertNotIn("private-", str(caught.exception))

    def test_bad_attempts_and_log_messages_do_not_echo_values(self):
        for pair in ([], [None], [None] * 3, (None, None), "private-raw"):
            with self.assertRaises(InputError):
                check_read_scope(pair, required=[])
        invalid = [
            "private-secret",
            ok({}, [A]),
            denied([]),
            {"status": "private-status"},
            {**read([A]), "sources": []},
            {**ok({}), "private-field": A},
            {**ok({}), "fetch": None},
        ]
        for changes in (
            {"count": True},
            {"count": MAX_FETCHES + 1},
            {"unknown": 2},
            {"unknown": False},
            {"complete": 1},
            {"keys": [A, A]},
            {"keys": []},
            {"keys": ["private secret"]},
            {"private-key": A},
        ):
            result = read([A])
            result["fetch"].update(changes)
            invalid.append(result)
        for attempt in invalid:
            with self.assertRaises(InputError) as caught:
                check_read_scope([read([OUTSIDE]), attempt], required=[A])
            self.assertNotIn("private", str(caught.exception))
