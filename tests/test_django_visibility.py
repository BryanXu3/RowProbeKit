"""Installed-package contract. No Django, fixture files or database required."""

import json
import unittest
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from io import StringIO
from itertools import product

from rowprobekit.django_visibility import check_visibility, selected_row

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
            ("selected", "selection"),
            ("probe", "probe"),
        ):
            for kind, label in ((TimeoutError, "timeout"), (RuntimeError, "error")):
                calls = []

                def broken(exc=kind, log=calls):
                    log.append(1)
                    raise exc("private callback details")

                self.check("error", stage + "_" + label, **{name: broken})
                self.assertEqual(calls, [1])

    def test_selected_and_declared_use_the_same_lookup_and_probe(self):
        calls = []

        def call(name, result):
            calls.append(name)
            return self.reader.select(result)

        def selected():
            calls.append("selected")
            return OLD

        result = self.check(
            "fail",
            "wrong_selection",
            lookup=lambda: call("lookup", NEW),
            selected=selected,
            fetched_keys=lambda: (NEW[0], OLD[0]),
            probe=lambda: call("probe", NEW),
        )
        self.assertEqual(calls, ["lookup", "selected", "probe"])
        self.assertEqual(result["declared"]["finding"], "current")
        self.assertEqual(result["selected"]["finding"], "wrong_origin")
        self.assertEqual(result["selected"]["reply"], "match")
        reverse = self.check(
            "fail",
            "wrong_claim",
            lookup=lambda: self.reader.select(OLD),
            selected=lambda: NEW,
            fetched_keys=lambda: (NEW[0], OLD[0]),
        )
        self.assertEqual((reverse["declared"]["verdict"], reverse["selected"]["verdict"]), ("fail", "pass"))

    def test_only_omitting_selected_is_an_opt_out(self):
        original = self.check("pass", "current")
        self.assertFalse({"declared", "selected", "fetched_rows"} & original.keys())
        self.check("review", "fetch_unknown", selected=lambda: NEW)
        self.check("review", "fetch_unknown", selected=lambda: NEW, fetched_keys=lambda: None)
        for selected in (None, False, lambda: None, lambda: (True, NEW[1]), lambda: (" ", 0)):
            result = self.check(
                "review", "selection_unknown", selected=selected, fetched_keys=lambda: (NEW[0],)
            )
            self.assertEqual(result["declared"]["verdict"], "pass")
            self.assertEqual(result["selected"]["verdict"], "review")

    def test_one_verdict_matches_the_two_separate_checks_across_2352_combinations(self):
        other = ("private-other", NEW[1])
        values = (OLD, NEW, (NEW[0], 11), other, None, (None, NEW[1]), (True, 0))
        receipts = ((), (OLD[0],), (NEW[0],), (OLD[0], NEW[0]), (" ",), (None,))
        priority = ("pass", "review", "fail", "error")

        def run(value, keys, visible, execute, **options):
            return check_visibility(
                self.reader,
                previous=OLD,
                expected=NEW,
                committed=NEW,
                lookup=lambda: self.reader.select(value) if execute else value,
                fetched_keys=lambda: keys,
                probe=lambda: self.reader.select(visible),
                **options,
            )["verdict"]

        for setup in product(receipts, (NEW, OLD, other, None), (True, False)):
            separate = [run(value, *setup) for value in values]
            for i, j in product(range(len(values)), repeat=2):
                joint = run(values[i], *setup, selected=lambda index=j: values[index])
                self.assertEqual(joint, max(separate[i], separate[j], key=priority.index))

    def test_missing_one_source_does_not_erase_a_proven_failure(self):
        options = {"fetched_keys": lambda: (OLD[0], NEW[0])}
        self.check(
            "fail", "wrong_origin", lookup=lambda: self.reader.select(OLD), selected=lambda: None, **options
        )
        self.check(
            "fail", "wrong_origin", lookup=lambda: self.reader.select(None), selected=lambda: OLD, **options
        )
        self.check(
            "review",
            "lookup_unknown",
            lookup=lambda: self.reader.select(None),
            selected=lambda: NEW,
            **options,
        )
        result = self.check(
            "review", "fetch_conflict", selected=lambda: OLD, fetched_keys=lambda: (NEW[0],)
        )
        self.assertEqual(result["selected"]["finding"], "fetch_conflict")

    def test_current_source_with_wrong_amount_and_old_reader_are_distinct(self):
        result = self.check(
            "fail",
            "wrong_selection",
            selected=lambda: (NEW[0], NEW[1] - 1),
            fetched_keys=lambda: (NEW[0],),
        )
        self.assertEqual(result["selected"]["finding"], "wrong_reply")
        options = {"lookup": lambda: OLD, "selected": lambda: OLD, "fetched_keys": lambda: ()}
        self.check("fail", "reuse_possible", **options)
        self.check("fail", "reader_behind", probe=lambda: self.reader.select(OLD), **options)

    def test_selection_evidence_must_be_passive_on_the_original_connection(self):
        def switch():
            self.reader.connection = object()
            return NEW

        for fn, why in ((switch, "reader_changed"), (self.reader.select, "observer_query")):
            result = self.check("review", why, selected=fn, fetched_keys=lambda: (NEW[0],))
            self.assertIsNone(result["probe_selects"])

    def test_fetch_log_seals_before_selection_can_advance_a_cursor(self):
        seen = [OLD[0]]

        def advances_log():
            seen.append(NEW[0])
            return NEW

        result = self.check(
            "review", "fetch_conflict", selected=advances_log, fetched_keys=lambda: tuple(seen)
        )
        self.assertEqual(result["fetched_rows"], 1)
        self.assertEqual(len(seen), 2)

    def test_flat_values_are_not_identity_tokens(self):
        from enum import Enum

        class Shared(Enum):
            SINGLE = "common"

        for row in (None, True, "A", 3, 0.5, b"a", Shared.SINGLE, Ellipsis, NotImplemented):
            self.assertIsNone(
                selected_row(((row, NEW[0]),), ((row, NEW[1]),), rendered=NEW[1], direct=True)
            )

    def test_terminal_binding_uses_identity_without_rendering_or_querying_a_lazy_page(self):
        class Private:
            def __eq__(self, other):
                raise AssertionError("No model comparisons")

            def __repr__(self):
                raise AssertionError("No model strings")

            def __iter__(self):
                raise AssertionError("No lazy page evaluation")

        row, other = Private(), Private()
        page = ((row, NEW[0]), (other, OLD[0]))
        events = ((row, NEW[1]),)
        self.assertEqual(selected_row(page, events, rendered=NEW[1], direct=True), NEW)
        for rows, observed, final, direct in (
            (Private(), events, NEW[1], True),
            (page, ((Private(), NEW[1]),), NEW[1], True),
            (page + page, events, NEW[1], True),
            (page, events * 2, NEW[1], True),
            (page, events, NEW[1], False),
            (page, events, NEW[1], 1),
            (page, events, NEW[1] - 1, True),
            (page, events, Private(), True),
            (page, ((row, Private()),), NEW[1], True),
            (page, (), NEW[1], True),
            (((None, NEW[0]),), ((None, NEW[1]),), NEW[1], True),
        ):
            self.assertIsNone(selected_row(rows, observed, rendered=final, direct=direct))


if __name__ == "__main__":
    unittest.main()
