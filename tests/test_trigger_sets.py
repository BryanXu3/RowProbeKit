"""Independent checks for bounded searches over public action aliases."""

import asyncio
import json
from collections import Counter
from contextlib import asynccontextmanager
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

from rowprobekit import (
    HistoryTrial,
    InputError,
    TriggerSets,
    canonical,
    isolate_history,
    ok,
    trigger_sets,
    trigger_sets_async,
    unavailable,
    validate_history,
)
from rowprobekit.history_demo import expense_factory, expense_plan

GOOD = ok({"privateField": "privateExpected"}, ["privateExpectedSource"])
BAD = ok({"privateField": ["privateActual", False]}, ["privateA", "privateB"])
OTHER = ok(BAD["data"], ["privateOther"])


def trial_for(word):
    return HistoryTrial(
        {
            "format": "rowprobekit/history-plan-v1",
            "name": "local",
            "steps": [
                {
                    "id": key,
                    "request": {"privateKey": key},
                    "expect": GOOD["data"],
                    "sources": GOOD["sources"],
                }
                for key in dict.fromkeys(word)
            ],
            "paths": [list(word)],
        }
    )


def reader(respond):
    def start():
        history = ""

        def read(request):
            nonlocal history
            history += request["privateKey"]
            return respond(history)

        return read

    return start


reference = reader(lambda _: GOOD)


def evaluate(word, responses, **options):
    return trigger_sets(
        trial_for(word), list(word), reference, reader(lambda h: responses.get(h, GOOD)), **options
    )


def rows(result):
    return {"".join(r.path): (r.outcome, r.reason) for r in result.sequences}


class TriggerSetTests(TestCase):
    def test_minimal_plan_keeps_nonshortest_minima_and_every_needed_cold_control(self):
        answers = {"abcdz": BAD, "az": BAD, "bcz": BAD}
        original = trial_for("abcdz")
        result = evaluate("abcdz", answers)
        focused = result.minimal_trial(original)
        self.assertEqual(focused.plan["paths"], [list("az"), list("bcz")])
        self.assertEqual([s["id"] for s in focused.plan["steps"]], list("abcz"))
        self.assertEqual(original.plan["paths"], [list("abcdz")])
        report = focused.compare(reference, reader(lambda h: answers.get(h, GOOD)))
        self.assertEqual(report["verdict"], "fail")
        self.assertEqual(
            [r["path"] for r in report["paths"]], [[k] for k in "abcz"] + focused.plan["paths"]
        )
        with self.assertRaises(InputError):
            result.minimal_trial(trial_for("abcz"))
        for partial in (evaluate("abcdz", answers, max_sequences=6), evaluate("abcdz", {})):
            with self.assertRaises(InputError):
                partial.minimal_trial(original)
        single = evaluate("abcdz", {"z": BAD, "abcdz": BAD}).minimal_trial(original)
        self.assertEqual(single.plan["paths"], [])
        self.assertEqual([step["id"] for step in single.plan["steps"]], ["z"])

    def test_regression_trial_keeps_the_full_gate_when_the_fault_changes(self):
        plan = trial_for("abcdz").plan
        plan["paths"].extend([list("dz"), list("az")])
        original = HistoryTrial(plan)
        initial = reader(lambda word: BAD if word in ("abcdz", "az", "bcz") else GOOD)
        result = trigger_sets(original, list("abcdz"), reference, initial)
        focused = result.minimal_trial(original)
        augmented = result.regression_trial(original)
        self.assertEqual(augmented.paths, (*original.paths, tuple("bcz")))
        self.assertEqual(augmented.plan["steps"], original.plan["steps"])
        self.assertEqual(original.plan, plan)
        # A new failure may require the original session, another path, an
        # independent cold control, or one of the newly discovered histories.
        for word in ("abcdz", "dz", "d", "bcz"):
            with self.subTest(word=word):
                new = reader(lambda h, word=word: OTHER if h == word else GOOD)
                self.assertEqual(augmented.compare(reference, new)["verdict"], "fail")
                expected = "fail" if word == "bcz" else "pass"
                self.assertEqual(focused.compare(reference, new)["verdict"], expected)
        with self.assertRaises(InputError):
            result.regression_trial(trial_for("abcdz"))
        with (
            patch("rowprobekit.history_spec.MAX_PATHS", len(original.paths)),
            self.assertRaises(InputError),
        ):
            result.regression_trial(original)
        self.assertEqual(original.plan, plan)

    def test_no_change_preserves_depth_plan_identity_and_partial_results_never_trim_it(self):
        plan = trial_for("abz").plan
        del plan["paths"]
        trial = HistoryTrial(plan | {"depth": 3})
        fail = reader(lambda h: BAD if h in ("abz", "az") else GOOD)
        for kwargs in ({}, {"max_sequences": 1}):
            result = trigger_sets(trial, list("abz"), reference, fail, **kwargs)
            self.assertEqual(result.complete, not kwargs)
            self.assertIs(result.regression_trial(trial), trial)
        passed = trigger_sets(trial, list("abz"), reference, reference)
        self.assertIs(passed.regression_trial(trial), trial)

    def test_all_128_nonmonotone_truth_tables_for_three_preceding_actions(self):
        # The full 111 mask always fails. Every other endpoint can fail independently.
        words = {
            mask: tuple(k for i, k in enumerate("abc") if mask & (1 << i)) + ("z",) for mask in range(8)
        }
        trial = trial_for("abcz")
        for bits in range(128):
            same = {7} | {m for m in range(7) if bits & (1 << m)}
            positive = {"".join(words[m]) for m in same}
            result = trigger_sets(
                trial,
                words[7],
                reference,
                reader(lambda h, selected=positive: BAD if h in selected else GOOD),
            )
            smallest = min(mask.bit_count() for mask in same)
            minima = {words[m] for m in same if not any(n != m and n & m == n for n in same)}
            shortest = {words[m] for m in same if m.bit_count() == smallest}
            required = {key for i, key in enumerate("abc") if all(m & (1 << i) for m in same)}
            with self.subTest(bits=bits):
                self.assertTrue(result.complete)
                self.assertEqual(result.total, 8)
                self.assertEqual(set(result.same), {words[m] for m in same})
                self.assertEqual(set(result.minimal), minima)
                self.assertEqual(set(result.shortest), shortest)
                self.assertEqual(set(result.required), required)
                self.assertEqual(len(result.controls), 3 * len(same))

    def test_equal_cost_alternatives_and_larger_incomparable_minimum(self):
        result = evaluate("abcdz", dict.fromkeys(("az", "bz", "cdz", "abcdz"), BAD))
        self.assertIsInstance(result, TriggerSets)
        self.assertEqual(result.shortest, (tuple("az"), tuple("bz")))
        self.assertEqual(result.minimal, (*result.shortest, tuple("cdz")))
        self.assertEqual(result.required, ())
        # All immediate deletions of the full word pass. It still has proper failing subsequences.
        for edge in result.controls:
            self.assertEqual(edge["outcome"], "pass")
        self.assertTrue(any(r["edit"] == "add" for r in result.controls))
        self.assertTrue(any(r["from"] == list("abcdz") for r in result.controls))

    def test_repeat_counts_survive_position_deduplication_and_unchanged_shrink(self):
        path = ["north", "revoked", "north", "south"]
        trial = HistoryTrial(expense_plan() | {"paths": [path]})
        args = trial, path, expense_factory("control"), expense_factory("repeat")
        result = trigger_sets(*args)
        legacy = isolate_history(*args)
        self.assertEqual(result.report, legacy.report)
        self.assertEqual((result.total, legacy.tested), (7, 7))
        self.assertEqual(result.minimal, (legacy.sequence,))
        self.assertEqual(result.required, ("north", "north"))
        edit = next(r for r in result.controls if r["to"] == ["north", "south"])
        self.assertEqual((edit["positions"], edit["outcome"]), ([1, 2], "pass"))
        self.assertEqual(trigger_sets(*args, outputs_only=True).reason, "no_failure")
        self.assertEqual(result.focused_trial(trial, legacy.sequence).paths[-1], legacy.sequence)
        with self.assertRaises(InputError):
            result.focused_trial(trial_for("ab"), legacy.sequence)
        with self.assertRaises(InputError):
            result.focused_trial(trial, ["north", "south"])

    def test_endpoint_and_order_are_fixed_and_only_the_first_failure_is_explained(self):
        visited = Counter()

        def respond(h):
            visited[h] += 1
            return BAD if h in ("ac", "acd", "bad", "abcd", "abcde") else GOOD

        result = trigger_sets(trial_for("abcde"), tuple("abcde"), reference, reader(respond))
        self.assertEqual(result.prefix, tuple("abcd"))
        self.assertEqual(rows(result)["acd"], ("earlier", None))
        self.assertEqual(result.same, (tuple("abcd"),))
        self.assertEqual(result.calls, 2 * visited.total())
        self.assertEqual(visited["abcd"], 6)
        self.assertEqual(visited["abcde"], 2)
        self.assertNotIn("bad", visited)
        self.assertTrue(all(r.path[-1] == "d" for r in result.sequences))
        cold = evaluate("ab", {"a": BAD, "ab": OTHER})
        self.assertEqual((cold.prefix, cold.minimal, cold.total, cold.calls), (("a",), (("a",),), 1, 24))

    def test_type_strict_endpoint_and_origin_set_comparison_without_disclosing_values(self):
        visits = Counter()

        def respond(h):
            visits[h] += 1
            if h == "abcd" and visits[h] % 2 == 0:
                return ok(BAD["data"], list(reversed(BAD["sources"])))
            return {
                "ad": ok({"privateField": ["privateActual", 0]}, BAD["sources"]),
                "bd": OTHER,
                "cd": BAD,
                "abcd": BAD,
            }.get(h, GOOD)

        args = trial_for("abcd"), tuple("abcd"), reference, reader(respond)
        result = trigger_sets(*args)
        validate_history(result.report)
        self.assertEqual(result.minimal, (tuple("cd"),))
        self.assertEqual(rows(result)["ad"], ("different", None))
        self.assertEqual(rows(result)["bd"], ("different", None))
        self.assertNotIn("private", repr(result))
        summary = result.to_dict()
        self.assertNotIn("private", json.dumps(summary))
        self.assertEqual(json.loads(canonical(summary)), summary)
        self.assertEqual(trigger_sets(*args, outputs_only=True).minimal, (tuple("bd"), tuple("cd")))

    def test_an_unrelated_gap_blocks_shortest_but_not_a_proven_minimum(self):
        result = evaluate("abcz", {"az": ok(BAD["data"]), "bcz": BAD, "abcz": BAD})
        self.assertEqual(rows(result)["az"], ("unknown", "missing_source"))
        self.assertEqual((result.reason, result.unknown), ("incomplete", 1))
        self.assertEqual(result.minimal, (tuple("bcz"),))
        self.assertEqual(result.shortest, ())
        self.assertIsNone(result.required)
        result = evaluate("abc", {"b": unavailable(), "abc": BAD})
        self.assertEqual(rows(result)["bc"], ("unknown", "unavailable"))
        self.assertEqual((result.calls, result.minimal, result.shortest), (100, (), ()))
        self.assertEqual({r["outcome"] for r in result.controls}, {"pass", "unknown"})

    def test_original_reference_or_evidence_gaps_and_missing_subsequence_reference(self):
        for before, after in (
            ({"ab": BAD}, {"abc": BAD}),
            ({"abc": unavailable()}, {"abc": BAD}),
            ({}, {"a": ok(GOOD["data"]), "abc": BAD}),
            ({}, {"abc": ok(BAD["data"])}),
            ({}, {"ab": unavailable()}),
        ):
            result = trigger_sets(
                trial_for("abc"),
                list("abc"),
                reader(lambda h, table=before: table.get(h, GOOD)),
                reader(lambda h, table=after: table.get(h, GOOD)),
            )
            self.assertEqual((result.reason, result.tested, result.complete), ("incomplete", 0, False))
        result = trigger_sets(
            trial_for("abc"),
            list("abc"),
            reader(lambda h: BAD if h == "ac" else GOOD),
            reader(lambda h: BAD if h == "abc" else GOOD),
        )
        self.assertEqual(rows(result)["ac"], ("unknown", "reference"))
        self.assertEqual(result.minimal, ())

    def test_only_affected_subsequence_is_unknown_when_a_control_changes(self):
        for threshold in (1, 2):
            visits = Counter()

            def respond(h, count=visits, limit=threshold):
                count[h] += 1
                if h == "ac":
                    return BAD if count[h] <= limit else OTHER
                return BAD if h in ("bc", "abc") else GOOD

            result = trigger_sets(trial_for("abc"), tuple("abc"), reference, reader(respond))
            self.assertEqual(rows(result)["ac"], ("unknown", "unstable"))
            self.assertEqual((result.unknown, result.minimal), (1, (tuple("bc"),)))
            self.assertFalse(result.complete)
            self.assertEqual(visits["ac"], 4)

    def test_original_cold_evidence_cannot_be_overruled_by_later_replays(self):
        seen = Counter()

        def respond(h):
            seen[h] += 1
            return BAD if h == "abc" or (h == "c" and seen[h] > 2) else GOOD

        result = trigger_sets(trial_for("abc"), tuple("abc"), reference, reader(respond))
        self.assertEqual(rows(result)["c"], ("unknown", "unstable"))
        self.assertEqual(result.minimal, ())

    def test_changed_target_never_certifies_a_different_path(self):
        for threshold, reason in ((1, "incomplete"), (2, "changed"), (4, "changed")):
            visits = Counter()

            def respond(h, count=visits, limit=threshold):
                count[h] += 1
                if h == "abc" and count[h] > limit:
                    return OTHER
                return BAD if h in ("abc", "ac") else GOOD

            result = trigger_sets(trial_for("abc"), tuple("abc"), reference, reader(respond))
            self.assertEqual((result.reason, result.same, result.minimal), (reason, (), ()))
            self.assertEqual(result.report["verdict"], "fail")
            self.assertFalse(result.complete)

    def test_budget_caps_distinct_sequences_and_keeps_the_anchor(self):
        replies = {"ac": BAD, "bc": BAD, "abc": BAD}
        low = evaluate("abc", replies, max_sequences=1)
        self.assertEqual((low.reason, low.calls, low.tested, low.unknown), ("budget", 24, 0, 4))
        held = evaluate("abc", replies, max_sequences=2)
        self.assertEqual((held.tested, held.unknown, held.same, held.minimal), (2, 2, (tuple("abc"),), ()))
        part = evaluate("abc", replies, max_sequences=3)
        self.assertEqual((part.tested, part.unknown, part.minimal), (3, 1, (tuple("ac"),)))
        self.assertEqual(rows(part)["bc"], ("unknown", "budget"))
        self.assertIsNone(part.required)
        self.assertFalse(part.complete)
        full = evaluate("abc", replies, max_sequences=4)
        self.assertEqual(full.shortest, (tuple("ac"), tuple("bc")))
        self.assertTrue(full.complete)

    def test_depth_eight_limit_and_oversized_projection(self):
        result = evaluate("abcdefgh", {"abcdefgh": BAD})
        self.assertEqual((result.tested, result.unknown), (128, 0))
        self.assertEqual(result.minimal, (tuple("abcdefgh"),))
        plan = trial_for("abcd").plan
        request = plan["steps"][0]["request"]
        request["padding"] = ""
        request["padding"] = "x" * (256 * 1024 - len(canonical(plan)))
        result = trigger_sets(
            HistoryTrial(plan), tuple("abcd"), reference, reader(lambda h: BAD if h == "abcd" else GOOD)
        )
        self.assertEqual((result.reason, result.tested, result.calls, result.unknown), ("limit", 0, 32, 8))

    def test_private_exception_is_redacted_and_never_turns_into_a_call_estimate(self):
        def respond(h):
            if h == "ac":
                raise RuntimeError("privateFailure")
            return BAD if h == "abc" else GOOD

        result = trigger_sets(trial_for("abc"), list("abc"), reference, reader(respond))
        self.assertEqual((result.reason, result.calls, result.same), ("interrupted", None, ()))
        self.assertNotIn("private", repr(result))
        with self.assertRaises(InputError) as raised:
            trigger_sets(trial_for("ac"), list("ac"), reference, reader(respond))
        self.assertNotIn("private", str(raised.exception))

    def test_invalid_requests_do_not_start_factories(self):
        trial = trial_for("ab")

        def forbidden():
            self.fail("Unexpected application start")

        for budget in (0, True, 129, 1.0):
            with self.assertRaises(InputError):
                trigger_sets(trial, tuple("ab"), forbidden, forbidden, max_sequences=budget)
        for path in ("ab", ["a"], ["b", "a"], ["a", 1]):
            with self.assertRaises(InputError):
                trigger_sets(trial, path, forbidden, forbidden)
        with self.assertRaises(InputError):
            trigger_sets(trial, tuple("ab"), forbidden, forbidden, before="same", after="same")


class AsyncTriggerSetTests(IsolatedAsyncioTestCase):
    async def test_async_factories_close_serially_and_propagate_cancellation(self):
        active = 0
        cancel = False

        @asynccontextmanager
        async def start():
            nonlocal active
            self.assertEqual(active, 0)
            active += 1

            async def respond(h):
                if cancel and h == "ac":
                    raise asyncio.CancelledError
                return BAD if h in ("ac", "abc") else GOOD

            try:
                yield reader(respond)()
            finally:
                active -= 1

        args = trial_for("abc"), tuple("abc"), reference, start
        expected = evaluate("abc", {"ac": BAD, "abc": BAD})
        self.assertEqual(await trigger_sets_async(*args), expected)
        self.assertEqual(active, 0)
        cancel = True
        with self.assertRaises(asyncio.CancelledError):
            await trigger_sets_async(*args)
        self.assertEqual(active, 0)
