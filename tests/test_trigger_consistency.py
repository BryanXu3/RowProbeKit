"""Identical session prefixes supply evidence even when another call follows."""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from rowprobekit import (
    HistoryTrial,
    InputError,
    canonical,
    ok,
    trigger_sets,
    trigger_sets_async,
    unavailable,
)
from rowprobekit.cli import main
from rowprobekit.history_cli import HistoryExample
from rowprobekit.history_demo import expense_factory, expense_plan

GOOD = ok({"value": 0}, ["privateExpected"])
BAD = ok({"value": 1}, ["privateActual"])
OTHER = ok({"value": 1}, ["privateOther"])


def plan(*paths):
    return HistoryTrial(
        {
            "format": "rowprobekit/history-plan-v1",
            "name": "overlap",
            "steps": [
                {"id": c, "request": {"key": c}, "expect": GOOD["data"], "sources": GOOD["sources"]}
                for c in dict.fromkeys("".join(paths))
            ],
            "paths": [list(p) for p in paths],
        }
    )


def sessions(answer):
    # Every session starts empty. A test-controlled visit count injects a
    # disagreement at a known point in the original schedule or either sweep.
    visits = Counter()

    def start():
        history = ""

        def call(request):
            nonlocal history
            history += request["key"]
            visits[history] += 1
            return answer(history, visits[history])

        return call

    return start


def investigate(trial, answer, **options):
    reference = sessions(lambda *_: GOOD)
    return trigger_sets(trial, trial.plan["paths"][0], reference, sessions(answer), **options)


def outcomes(result):
    return {"".join(row.path): (row.outcome, row.reason) for row in result.sequences}


class PrefixConsistencyTests(TestCase):
    def test_original_longer_run_disagrees_with_both_replays(self):
        trial = plan("abc", "acd")

        def answer(word, visit):
            return BAD if word == "abc" or (word == "ac" and visit > 2) else GOOD

        result = investigate(trial, answer)
        self.assertEqual((result.reason, result.unknown, result.calls), ("incomplete", 1, 120))
        self.assertEqual(outcomes(result)["ac"], ("unknown", "unstable"))
        self.assertEqual(result.same, (tuple("abc"),))
        self.assertEqual((result.minimal, result.shortest, result.required), ((), (), None))
        self.assertEqual(result.report["paths"][-1]["gate"], "pass")
        self.assertEqual(result.report["verdict"], "fail")
        self.assertEqual(result.focused_trial(trial, list("abc")).paths[-1], tuple("abc"))
        with self.assertRaises(InputError):
            result.focused_trial(trial, list("ac"))
        with self.assertRaises(InputError):
            result.minimal_trial(trial)
        public = result.to_dict()
        self.assertFalse(public["complete"])
        self.assertNotIn("private", json.dumps(public))
        edge = next(row for row in public["controls"] if row["to"] == list("ac"))
        self.assertEqual(edge["outcome"], "unknown")

    def test_explicit_path_cannot_overrule_same_redacted_error_with_different_sources(self):
        for paths, other_visits in ((("ac", "acd"), (2, 4)), (("acd", "ac"), (1, 3))):
            trial = plan("abc", *paths)

            def answer(word, visit, swapped=other_visits):
                if word == "ac" and visit in swapped:
                    return OTHER
                return BAD if word in ("ac", "bc", "abc") else GOOD

            full = investigate(trial, answer)
            self.assertEqual(outcomes(full)["ac"], ("unknown", "unstable"))
            self.assertEqual(full.minimal, (tuple("bc"),))
            self.assertEqual(full.shortest, full.minimal)
            self.assertIsNone(full.required)
            self.assertEqual(full.focused_trial(trial, list("bc")).paths[-1], tuple("bc"))
            visible = investigate(trial, answer, outputs_only=True)
            self.assertTrue(visible.complete)
            self.assertEqual(visible.minimal, (tuple("ac"), tuple("bc")))

    def test_gaps_and_bad_references_in_an_original_prefix_remain_inconclusive(self):
        trial = plan("abc", "acd")
        for side in ("reference", "candidate"):
            for gap in (unavailable(), ok(GOOD["data"])):

                def answer(word, visit, missing=gap):
                    return missing if word == "ac" and visit <= 2 else GOOD

                def candidate(word, visit, reply=answer, affected=side):
                    if affected == "candidate" and word == "ac" and visit <= 2:
                        return reply(word, visit)
                    return BAD if word in ("ac", "abc") else GOOD

                before = answer if side == "reference" else lambda *_: GOOD
                result = trigger_sets(trial, list("abc"), sessions(before), sessions(candidate))
                self.assertEqual(outcomes(result)["ac"], ("unknown", "unstable"))
                self.assertFalse(result.complete)

    def test_contradictory_anchor_or_clean_path_stops_before_replay(self):
        trial = plan("abc", "abcd")
        for failures in ((1, 3), (2, 4)):

            def candidate(word, visit, fail=failures):
                return BAD if word == "abc" and visit in fail else GOOD

            result = investigate(trial, candidate)
            self.assertEqual((result.reason, result.tested, result.calls), ("incomplete", 0, 44))
            self.assertEqual(result.same, ())
            self.assertNotIn("private", repr(result))
            with self.assertRaises(InputError):
                result.minimal_trial(trial)

    def test_budget_never_promotes_a_prefix_seen_only_inside_another_path(self):
        trial = plan("abc", "acd")

        def answer(word, visit):
            return BAD if word == "abc" or (word == "ac" and visit > 2) else GOOD

        for cap, tested, unknown in ((1, 0, 4), (2, 2, 2), (3, 3, 2)):
            result = investigate(trial, answer, max_sequences=cap)
            self.assertEqual((result.reason, result.tested, result.unknown), ("budget", tested, unknown))
            self.assertEqual(outcomes(result)["ac"], ("unknown", "unstable" if cap == 3 else "budget"))
            self.assertIsNone(result.required)
            with self.assertRaises(InputError):
                result.minimal_trial(trial)

    def test_both_replay_sweeps_check_intermediate_occurrences_including_repeated_aliases(self):
        trial = plan("xazz")
        # Within each pass 'az' occurs once alone and once at the start of 'azz'.
        for disagree in ((2, 4), (6, 8), (2, 4, 6, 8)):

            def answer(word, visit, flipped=disagree):
                if word == "az" and visit in flipped:
                    return GOOD
                return BAD if word in ("xazz", "az") else GOOD

            result = investigate(trial, answer)
            self.assertEqual(outcomes(result)["az"], ("unknown", "unstable"))
            self.assertFalse(result.complete)
            self.assertNotIn(tuple("az"), result.same)
            self.assertEqual(result.minimal, ())
            asynchronous = asyncio.run(
                trigger_sets_async(trial, list("xazz"), sessions(lambda *_: GOOD), sessions(answer))
            )
            self.assertEqual(asynchronous, result)

    def test_later_gap_and_real_earlier_failure_do_not_invalidate_a_clean_prefix(self):
        trial = plan("xazz", "azd")

        def answer(word, _):
            if word == "azd":
                return unavailable()
            return BAD if word in ("xazz", "az") else GOOD

        result = investigate(trial, answer)
        self.assertTrue(result.complete)
        self.assertEqual(outcomes(result)["azz"], ("earlier", None))
        self.assertEqual(outcomes(result)["xaz"], ("pass", None))
        self.assertEqual(result.minimal, (tuple("az"),))
        self.assertEqual(result.minimal_trial(trial).plan["paths"], [list("az")])

    def test_intervening_actions_are_not_identical_prefixes(self):
        trial = plan("abcz", "abzd", "acz")

        def answer(word, _):
            return BAD if word in ("az", "abcz", "b") else GOOD

        result = investigate(trial, answer)
        self.assertTrue(result.complete)
        self.assertEqual(result.minimal, (tuple("az"),))
        self.assertEqual(outcomes(result)["abz"], ("pass", None))
        self.assertEqual(outcomes(result)["acz"], ("pass", None))
        self.assertEqual(outcomes(result)["bz"], ("earlier", None))

    def test_cli_keeps_the_full_starter_when_replay_prefixes_disagree(self):
        selected = ("other", "north", "south", "south")
        trial = HistoryTrial(expense_plan() | {"paths": [list(selected)]})
        aliases = {canonical(step["request"]): step["id"] for step in trial.plan["steps"]}
        visits = Counter()

        def start():
            history = ()
            control = expense_factory("control")()

            def read(request):
                nonlocal history
                history += (aliases[canonical(request)],)
                visits[history] += 1
                if history == selected or (history == ("north", "south") and visits[history] % 2):
                    return BAD
                return control(request)

            return read

        def expense(method):
            return start if method == "shared" else expense_factory(method)

        with TemporaryDirectory() as folder, redirect_stdout(StringIO()) as stream:
            starter = Path(folder) / "test_full.py"
            args = ["history", "--triggers", "--json", "--test", str(starter), "--path", *selected]
            with patch("rowprobekit.history_cli.expense_factory", expense):
                self.assertEqual(main(args), 1)
            self.assertEqual(
                starter.read_text(encoding="utf-8"), HistoryExample(trial, "shared").test_script()
            )
        summary = json.loads(stream.getvalue())
        self.assertEqual(summary["reason"], "incomplete")
        self.assertIsNone(summary["required"])
        self.assertNotIn("private", stream.getvalue())
