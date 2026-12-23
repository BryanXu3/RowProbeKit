"""Black-box checks for the public, synthetic grant preview adapter."""

from functools import partial
from itertools import combinations
from unittest import TestCase
from unittest.mock import Mock

from rowprobekit import InputError, check_grants

REQUEST = {
    "subject": "PersonQ",
    "app": "Portfolio",
    "feature": "Review",
    "field": "Budget",
    "action": "Read",
    "region": "East",
}
ALTERNATES = {key: f"Other{value}" for key, value in REQUEST.items()}


def preview(rows, request, reviewer_active):
    if not reviewer_active:
        return None
    return {"covered": any(row["active"] and request.items() <= row.items() for row in rows.values())}


def check(candidate, reference=preview, **options):
    inputs = {"request": REQUEST.copy(), "alternates": ALTERNATES.copy(), **options}
    return check_grants(reference, candidate, **inputs)


class GrantTests(TestCase):
    def test_default_uses_only_supplied_values_and_exercises_existence(self):
        calls = []

        def observe(rows, request, reviewer_active):
            calls.append((rows, request, reviewer_active))
            return preview(rows, request, reviewer_active)

        report = check(observe, name="inspect")
        self.assertEqual(report["verdict"], "pass")
        self.assertEqual({case["tool"] for case in report["cases"]}, {"inspect"})
        self.assertEqual(len(calls), report["summary"]["expected_calls_per_build"])
        seen = set()
        for rows, request, reviewer_active in calls:
            self.assertEqual(request, REQUEST)
            self.assertIs(type(reviewer_active), bool)
            for row in rows.values():
                self.assertEqual(row.keys(), REQUEST.keys() | {"active", "role"})
                self.assertIs(type(row["active"]), bool)
                self.assertIs(type(row["role"]), str)
                self.assertTrue(row["role"])
                for key, value in REQUEST.items():
                    self.assertIn(row[key], (value, ALTERNATES[key]))
            if not reviewer_active:
                continue
            exact = [r for r in rows.values() if request.items() <= r.items()]
            live = [r for r in exact if r["active"]]
            if not rows:
                seen.add("empty")
            if exact and not live:
                seen.add("inactive")
            if len(live) == 1 and any(r["active"] and r not in live for r in rows.values()):
                seen.add("one among several")
            if any(a == b for a, b in combinations(live, 2)):
                seen.add("duplicate")
        self.assertEqual(seen, {"empty", "inactive", "one among several", "duplicate"})

    def test_omitting_any_single_dimension_is_a_regression(self):
        def omit(rows, request, reviewer_active, *, key):
            return preview(rows, {k: v for k, v in request.items() if k != key}, reviewer_active)

        for key in REQUEST:
            with self.subTest(key=key):
                report = check(partial(omit, key=key))
                self.assertEqual(report["verdict"], "fail")
                self.assertGreater(report["summary"]["transitions"]["regression"], 0)

    def test_neither_build_can_stitch_fragments_even_within_one_role(self):
        def stitch(rows, request, reviewer_active, *, cross_role):
            live = [r for r in rows.values() if r["active"] and r["subject"] == request["subject"]]
            if not reviewer_active or (len({r["role"] for r in live}) > 1) != cross_role:
                return preview(rows, request, reviewer_active)
            return {"covered": all(any(r[k] == v for r in live) for k, v in request.items())}

        for cross_role in (False, True):
            with self.subTest(cross_role=cross_role):
                wrong = partial(stitch, cross_role=cross_role)
                report = check(wrong, reference=wrong)
                self.assertEqual(report["verdict"], "fail")
                self.assertGreater(report["summary"]["transitions"]["persistent"], 0)

    def test_denial_false_and_extra_data_are_distinct(self):
        def incorrect(rows, request, reviewer_active):
            result = preview(rows, request, reviewer_active)
            if result is None:
                return {"covered": False}
            if not result["covered"]:
                return None
            return {**result, "debug": request["subject"]}

        report = check(incorrect)
        self.assertEqual(report["verdict"], "fail")
        codes = {f["code"] for case in report["cases"] for f in case["after"]["findings"]}
        self.assertTrue({"DENIAL_NOT_ENFORCED", "UNEXPECTED_DENIAL", "EXTRA_FIELDS"} <= codes)
        self.assertNotIn(REQUEST["subject"], str(report))

    def test_literal_edits_expose_case_and_joined_key_collisions_without_a_real_match(self):
        folded, joined = set(), set()

        def observe(rows, request, reviewer_active):
            result = preview(rows, request, reviewer_active)
            if result == {"covered": False}:
                for row in rows.values():
                    if not row["active"]:
                        continue
                    changed = tuple(k for k in REQUEST if row[k] != request[k])
                    if len(changed) == 1:
                        key = changed[0]
                        if row[key].casefold() == request[key].casefold():
                            folded.add(key)
                    if len(changed) == 2:
                        for a, b in (changed, changed[::-1]):
                            if row[a] + row[b] == request[a] + request[b]:
                                joined.add(changed)
            return result

        report = check(observe, literal_edits=True)
        self.assertEqual(report["verdict"], "pass")
        self.assertEqual(folded, set(REQUEST))
        self.assertEqual(joined, set(combinations(REQUEST, 2)))

    def test_single_digits_have_no_case_or_other_nonempty_split(self):
        values = set()

        def observe(rows, request, reviewer_active):
            values.update(row[k] for row in rows.values() for k in request)
            return preview(rows, request, reviewer_active)

        report = check(
            observe,
            request=dict.fromkeys(REQUEST, "1"),
            alternates=dict.fromkeys(REQUEST, "2"),
            literal_edits=True,
        )
        self.assertEqual(report["verdict"], "pass")
        self.assertEqual(values, {"1", "2"})

    def test_each_call_gets_independent_dictionaries_in_both_builds(self):
        request, alternates = REQUEST.copy(), ALTERNATES.copy()
        objects = []

        def mutate(rows, query, reviewer_active):
            result = preview(rows, query, reviewer_active)
            objects.extend((rows, query, *rows.values()))
            for row in rows.values():
                row.clear()
            rows.clear()
            query.clear()
            return result

        report = check_grants(mutate, mutate, request=request, alternates=alternates)
        self.assertEqual(report["verdict"], "pass")
        self.assertEqual((request, alternates), (REQUEST, ALTERNATES))
        self.assertEqual(len({id(obj) for obj in objects}), len(objects))

    def test_invalid_input_never_reaches_either_callback(self):
        callback = Mock(wraps=preview)
        for mapping, seed in (("request", REQUEST), ("alternates", ALTERNATES)):
            missing = seed.copy()
            del missing["action"]
            for bad in (
                None,
                missing,
                dict(seed, reviewer_active="yes"),
                dict(seed, app=""),
                dict(seed, field=1),
            ):
                with self.subTest(mapping=mapping, bad=bad), self.assertRaises(InputError):
                    check(callback, reference=callback, **{mapping: bad})
        for bad in (
            {"literal_edits": 1},
            {"alternates": dict(ALTERNATES, app=REQUEST["app"])},
            {"name": ""},
        ):
            with self.subTest(bad=bad), self.assertRaises(InputError):
                check(callback, reference=callback, **bad)
        callback.assert_not_called()

    def test_callback_error_is_redacted(self):
        def broken(*_args):
            raise RuntimeError("PrivateFixtureDetail")

        with self.assertRaises(InputError) as caught:
            check(broken)
        self.assertNotIn("PrivateFixtureDetail", str(caught.exception))
