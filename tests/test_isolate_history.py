"""A shorter history must reproduce the same observed error on fresh instances."""

import asyncio
import json
import runpy
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, TestCase

from rowprobekit import (
    HistoryTrial,
    InputError,
    Reproduction,
    canonical,
    isolate_history,
    isolate_history_async,
    load,
    ok,
    unavailable,
    validate_history,
)
from rowprobekit.cli import main
from rowprobekit.history_demo import expense_factory, expense_plan

LONG_PATH = "other north limited north other revoked south other".split()
GOOD = ok({"privateValue": "privateExpected"}, ["privateOrigin"])
BAD = ok({"privateValue": ["privateActual", False]}, ["privateA", "privateB"])


def trial_for(word):
    return HistoryTrial(
        {
            "format": "rowprobekit/history-plan-v1",
            "name": "local",
            "steps": [
                {"id": x, "request": {"privateId": x}, "expect": GOOD["data"], "sources": GOOD["sources"]}
                for x in dict.fromkeys(word)
            ],
            "paths": [list(word)],
        }
    )


def reader(respond):
    def start():
        history = ""

        def read(request):
            nonlocal history
            history += request["privateId"]
            return respond(history)

        return read

    return start


reference = reader(lambda _: GOOD)


class IsolationTests(TestCase):
    def test_preserves_first_failing_step_full_value_and_required_origin_set(self):
        trial = trial_for("abdc")
        visits = Counter()

        def respond(word):
            visits[word] += 1
            if word == "abd" and visits[word] % 2 == 0:
                return ok(BAD["data"], list(reversed(BAD["sources"])))
            return {
                "ad": ok({"privateValue": ["privateActual", 0]}, BAD["sources"]),
                "bd": ok(BAD["data"], ["privateOther"]),
                "abd": BAD,
                "abdc": BAD,
            }.get(word, GOOD)

        candidate = reader(respond)
        result = isolate_history(trial, list("abdc"), reference, candidate)
        self.assertIsInstance(result, Reproduction)
        self.assertEqual(
            (result.reason, result.prefix, result.sequence), ("confirmed", tuple("abd"), tuple("abd"))
        )
        self.assertEqual((result.tested, result.unresolved, result.calls), (4, 0, 96))
        self.assertEqual(result.calls, 2 * visits.total())
        self.assertEqual(visits["abd"], 6)  # Two passes each for original, search and confirmation.
        self.assertNotIn("private", repr(result))
        for report in (result.report, result.replay):
            validate_history(report)
        self.assertEqual(result.report, trial.compare(reference, candidate))
        self.assertEqual(result.replay, result.focused_trial(trial).compare(reference, candidate))
        with self.assertRaises(InputError):
            result.focused_trial(trial_for("abd"))
        weakened = isolate_history(trial, list("abdc"), reference, candidate, outputs_only=True)
        self.assertEqual(weakened.sequence, tuple("bd"))

    def test_reordered_calls_and_a_failing_lead_in_cannot_explain_the_endpoint(self):
        visited = set()

        def respond(h):
            visited.add(h)
            return BAD if h in ("ac", "ace", "bae", "bce", "abcde") else GOOD

        result = isolate_history(trial_for("abcde"), tuple("abcde"), reference, reader(respond))
        self.assertNotIn("bae", visited)
        self.assertIn("ace", visited)
        self.assertEqual((result.sequence, result.tested), (tuple("bce"), 16))

    def test_missing_origins_and_interrupted_shorter_paths_remain_inconclusive(self):
        trial = trial_for("abc")
        replies = {"c": ok(BAD["data"]), "b": unavailable(), "abc": BAD}
        result = isolate_history(trial, tuple("abc"), reference, reader(lambda h: replies.get(h, GOOD)))
        self.assertEqual(
            (result.reason, result.sequence, result.unresolved), ("confirmed", tuple("abc"), 2)
        )
        self.assertEqual(result.replay["verdict"], "fail")
        self.assertEqual(result.report["summary"]["after"]["cold"]["fail"], 1)
        self.assertEqual(result.calls, 4 * (6 + 10 + 6) - 2)  # Both candidate runs skip c after b.

    def test_different_errors_in_either_pass_search_or_confirmation_stop_isolation(self):
        trial = trial_for("abc")
        for word, after, reason in (("abc", 1, "incomplete"), ("abc", 2, "changed"), ("ac", 2, "changed")):
            with self.subTest(word=word, after=after):
                visits = Counter()

                def respond(h, target=word, threshold=after, seen=visits):
                    seen[h] += 1
                    if h == target and seen[h] > threshold:
                        return ok({"privateValue": "privateChanged"}, BAD["sources"])
                    return BAD if h in ("abc", "ac") else GOOD

                result = isolate_history(trial, tuple("abc"), reference, reader(respond))
                self.assertEqual((result.reason, result.sequence, result.replay), (reason, (), None))
                self.assertEqual(result.report["verdict"], "fail")
                with self.assertRaises(InputError):
                    result.focused_trial(trial)

    def test_first_failure_requires_clean_lead_in_and_reference(self):
        trial = trial_for("abc")
        for old, new in (
            ({"abc": unavailable()}, {"abc": BAD}),
            ({"ab": BAD}, {"abc": BAD}),
            ({}, {"a": ok(GOOD["data"]), "abc": BAD}),
            ({}, {"abc": ok(BAD["data"])}),
        ):
            with self.subTest(old=old, new=new):
                result = isolate_history(
                    trial,
                    tuple("abc"),
                    reader(lambda h, r=old: r.get(h, GOOD)),
                    reader(lambda h, r=new: r.get(h, GOOD)),
                )
                self.assertEqual((result.reason, result.tested, result.replay), ("incomplete", 0, None))
                self.assertEqual(result.report["verdict"], "fail")

    def test_cold_failure_can_be_confirmed_in_a_single_step(self):
        trial = trial_for("ab")
        result = isolate_history(trial, tuple("ab"), reference, reader(lambda h: BAD if h == "a" else GOOD))
        self.assertEqual((result.prefix, result.sequence, result.tested), (("a",), ("a",), 1))
        self.assertEqual(result.focused_trial(trial).paths, (("a",),))

    def test_derived_plan_limit_preserves_original_verdict_and_cost(self):
        plan = trial_for("abcd").plan
        request = plan["steps"][0]["request"]
        request["padding"] = ""
        request["padding"] = "x" * (256 * 1024 - len(canonical(plan)))
        trial = HistoryTrial(plan)
        candidate = reader(lambda h: BAD if h == "abcd" else GOOD)
        result = isolate_history(trial, tuple("abcd"), reference, candidate)
        self.assertEqual(
            (result.reason, result.tested, result.calls, result.replay), ("limit", 0, 32, None)
        )
        self.assertEqual(result.report, trial.compare(reference, candidate))
        self.assertEqual(result.report["verdict"], "fail")

    def test_application_error_in_search_preserves_original_report_without_a_false_cost(self):
        def respond(h):
            if h == "ac":
                raise RuntimeError("privateFailure")
            return BAD if h == "abc" else GOOD

        trial = trial_for("abc")
        result = isolate_history(trial, tuple("abc"), reference, reader(respond))
        self.assertEqual((result.reason, result.calls, result.replay), ("interrupted", None, None))
        self.assertEqual(result.report["verdict"], "fail")
        self.assertNotIn("private", repr(result))
        with self.assertRaises(InputError):
            isolate_history(trial_for("ac"), tuple("ac"), reference, reader(respond))


class AsyncIsolationTests(IsolatedAsyncioTestCase):
    async def test_same_result_and_cancellation_propagates_during_search(self):
        trial = trial_for("abc")
        candidate = reader(lambda h: BAD if h in ("ac", "abc") else GOOD)
        cancel = False

        async def start():
            def respond(h):
                if cancel and h == "ac":
                    raise asyncio.CancelledError
                return BAD if h in ("ac", "abc") else GOOD

            return reader(respond)()

        expected = isolate_history(trial, tuple("abc"), reference, candidate)
        self.assertEqual(expected.sequence, tuple("ac"))
        self.assertEqual(await isolate_history_async(trial, tuple("abc"), reference, start), expected)
        cancel = True
        with self.assertRaises(asyncio.CancelledError):
            await isolate_history_async(trial, tuple("abc"), reference, start)


class ShrinkCLITests(TestCase):
    def call(self, status, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            actual = main(["history", "--shrink", *map(str, args)])
        self.assertEqual(actual, status, err.getvalue())
        self.assertEqual(bool(err.getvalue()), status == 2)
        return out.getvalue()

    def test_eight_steps_keep_full_receipt_and_write_a_runnable_three_step_test(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        script, receipt = root / "focused.py", root / "receipt"
        trial = HistoryTrial(expense_plan() | {"paths": [LONG_PATH]})
        original = trial.compare(
            expense_factory("control"), expense_factory("repeat"), before="control", after="repeat"
        )
        args = ["--method", "repeat", "--path", *LONG_PATH, "--expect-plan", trial.digest]
        out = self.call(1, *args, "--test", script, "--out", receipt)
        self.assertIn("north → north → south", out)
        self.assertRegex(out, r"\b54\b")  # Distinct ordered subsets of the six actions preceding south.
        self.assertRegex(out, r"\b980\b")  # 4 passes x (13 original + 227 search + 5 confirmation).
        self.assertEqual(load(receipt / "history.json"), original)
        generated = runpy.run_path(str(script))
        self.assertEqual(generated["PLAN"]["paths"], [["north", "north", "south"]])
        rerun = generated["run"]()
        self.assertEqual(rerun["verdict"], "fail")
        self.assertEqual(rerun["paths"][-1]["after"][1][-1], {"reply": "match", "origin": "different"})
        self.assertNotEqual(rerun["plan_sha256"], original["plan_sha256"])

    def test_no_reproduction_keeps_the_full_test_and_pass_or_review_exit(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        for method, status in (("safe", 0), ("untraced", 3)):
            with self.subTest(method=method):
                script = root / f"{method}.py"
                raw = self.call(
                    status, "--method", method, "--path", *LONG_PATH, "--json", "--test", script
                )
                generated = runpy.run_path(str(script))
                self.assertEqual(generated["PLAN"]["paths"], [LONG_PATH])
                self.assertEqual(generated["run"](), json.loads(raw))

    def test_requires_one_explicit_path(self):
        self.call(2)
        self.call(2, "--path", "north", "south", "--path", "north", "limited")
