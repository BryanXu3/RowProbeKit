"""Installed-package contract. No Django, fixture files or database required."""

import json
import unittest
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from io import StringIO

from rowprobekit.django_visibility import check_visibility

OLD = ("private-old", 987654)
NEW = ("private-new", 987654)


class Reader:
    """Expose only the synchronous wrapper interface used by the checker."""

    in_atomic_block = False
    wrapper = None

    def __init__(self):
        self.connection = object()

    def get_autocommit(self):
        return not self.in_atomic_block

    @contextmanager
    def execute_wrapper(self, wrapper):
        saved, self.wrapper = self.wrapper, wrapper
        try:
            yield
        finally:
            self.wrapper = saved

    def select(self, result=NEW):
        return self.wrapper(lambda *_: result, "SELECT private_field", [987654], False, {})


class VisibilityTests(unittest.TestCase):
    def setUp(self):
        self.reader = Reader()

    def check(self, verdict, finding, **changes):
        options = {
            "previous": OLD,
            "expected": NEW,
            "committed": NEW,
            "lookup": self.reader.select,
            "probe": self.reader.select,
        }
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            result = check_visibility(self.reader, **(options | changes))
        self.assertEqual(output.getvalue(), "")
        self.assertNotRegex(json.dumps(result), "private|987654|SELECT|Error")
        self.assertIsNone(self.reader.wrapper)
        self.assertEqual((result["verdict"], result["finding"]), (verdict, finding))
        return result

    def test_complete_empty_capture_is_distinct_from_no_observer_and_unknown(self):
        def count_then_reuse():
            self.reader.select(2)
            return OLD

        baseline = self.check("fail", "wrong_origin", lookup=count_then_reuse)
        self.assertNotIn("fetched_rows", baseline)
        seen = self.check("fail", "reuse_possible", lookup=count_then_reuse, fetched_keys=lambda: ())
        self.assertEqual((seen["selects"], seen["fetched_rows"], seen["reply"]), (1, 0, "match"))
        unknown = self.check("review", "fetch_unknown", lookup=count_then_reuse, fetched_keys=lambda: None)
        self.assertIsNone(unknown["fetched_rows"])
        self.assertIsNone(unknown["probe_selects"])
        self.check("pass", "current", previous=NEW, lookup=lambda: NEW, fetched_keys=lambda: ())

    def test_multiple_rows_do_not_imply_which_was_used(self):
        def page():
            return NEW[0], OLD[0], NEW[0]

        self.assertEqual(self.check("pass", "current", fetched_keys=page)["fetched_rows"], 3)
        self.check("fail", "wrong_origin", lookup=lambda: self.reader.select(OLD), fetched_keys=page)
        self.check(
            "review", "lookup_unknown", lookup=lambda: self.reader.select((None, NEW[1])), fetched_keys=page
        )
        old_price = (NEW[0], OLD[1] - 1)
        self.check(
            "fail",
            "wrong_reply",
            previous=old_price,
            lookup=lambda: self.reader.select(old_price),
            fetched_keys=page,
        )

    def test_conflicting_query_source_or_probe_evidence_cannot_clear_the_test(self):
        self.check("review", "fetch_conflict", lookup=lambda: NEW, fetched_keys=lambda: (NEW[0],))
        self.check("review", "fetch_conflict", fetched_keys=lambda: (OLD[0],))
        self.check("review", "fetch_conflict", fetched_keys=lambda: ())
        self.check("review", "query_conflict", fetched_keys=lambda: (NEW[0],), corroborate=lambda: 0)
        self.check("review", "probe_unverified", probe=lambda: NEW)
        self.check("review", "reader_conflict", probe=lambda: self.reader.select(OLD))
        self.check(
            "fail",
            "reader_behind",
            lookup=lambda: OLD,
            fetched_keys=lambda: (),
            probe=lambda: self.reader.select(OLD),
        )

    def test_missing_or_disputed_commit_stops_before_lookup(self):
        for value, why in ((None, "commit_unknown"), (OLD, "commit_conflict")):
            result = self.check("review", why, committed=value, lookup=lambda: self.fail("unexpected read"))
            self.assertIsNone(result["selects"])

    def test_invalid_keys_are_not_compared_rendered_or_coerced(self):
        used = []

        class Private:
            def __repr__(self):
                used.append(1)
                raise AssertionError()

            __str__ = __repr__

            def __eq__(self, other):
                used.append(1)
                raise AssertionError()

        for keys in ((None,), (True,), ("  ",), (1,), (Private(),), [NEW[0]], Private()):
            self.check("review", "fetch_unknown", fetched_keys=lambda value=keys: value)
        self.check("review", "lookup_unknown", lookup=lambda: (Private(), NEW[1]))
        self.assertEqual(used, [])

    def test_observers_must_be_passive(self):
        self.check("review", "observer_query", fetched_keys=lambda: self.reader.select((NEW[0],)))
        self.check("review", "observer_query", corroborate=lambda: self.reader.select(1))

    def test_replacing_a_connection_or_changing_a_transaction_stops_the_probe(self):
        calls = []
        for stage in ("lookup", "fetched_keys", "corroborate"):

            def switch():
                self.reader.connection = object()
                return None

            result = self.check(
                "review", "reader_changed", **{stage: switch}, probe=lambda: calls.append(1)
            )
            self.assertIsNone(result["probe_selects"])
        self.assertEqual(calls, [])

        def probe():
            self.reader.in_atomic_block = True
            return self.reader.select()

        self.check("review", "reader_changed", probe=probe)

    def test_timeouts_and_faults_stop_once_and_disclose_only_the_stage(self):
        for name, stage in (
            ("lookup", "lookup"),
            ("corroborate", "corroboration"),
            ("fetched_keys", "fetch"),
            ("probe", "probe"),
        ):
            for kind, label in ((TimeoutError, "timeout"), (RuntimeError, "error")):
                calls = []

                def broken(exc=kind, log=calls):
                    log.append(1)
                    raise exc("private callback details")

                self.check("error", stage + "_" + label, **{name: broken})
                self.assertEqual(calls, [1])


if __name__ == "__main__":
    unittest.main()
