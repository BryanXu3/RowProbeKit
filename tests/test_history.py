"""Synthetic history plans, private replay and public receipt invariants."""

from copy import deepcopy
from itertools import islice, product
from unittest import TestCase

from rowprobekit import (
    HistoryTrial,
    InputError,
    canonical,
    denied,
    history_findings,
    loads,
    observed,
    ok,
    unavailable,
    validate_history,
)


def plan():
    return {
        "format": "rowprobekit/history-plan-v1",
        "name": "synthetic",
        "steps": [
            {
                "id": "a",
                "request": {"privateAccess": True},
                "expect": {"privateCount": 0},
                "sources": ["privateLine", "privateHeader"],
            },
            {"id": "b", "request": {"privateAccess": False}, "deny": True},
        ],
        "paths": [list("aba"), list("ab")],
    }


def correct():
    def read(request):
        if not request["privateAccess"]:
            return denied()
        return ok({"privateCount": 0}, ["privateHeader", "privateLine"])

    return read


def run(log, sequence, attempt=1):
    return next(r for r in log["runs"] if r["path"] == list(sequence) and r["attempt"] == attempt)


class HistoryPlanTests(TestCase):
    def test_depth_includes_repetitions_and_frozen_cold_controls(self):
        source = plan()
        del source["paths"]
        trial = HistoryTrial(source | {"depth": 2})
        source["steps"].clear()
        trial.plan["steps"].clear()
        self.assertEqual(["".join(p) for p in trial.paths], ["a", "b", "aa", "ab", "ba", "bb"])
        self.assertEqual(trial.calls_per_pass, 10)
        self.assertEqual(trial.plan["steps"], plan()["steps"])

    def test_ambiguous_plans_and_invalid_paths(self):
        base = plan()
        del base["paths"]
        read, refusal = base["steps"]
        for changes in (
            {},
            {"depth": True},
            {"depth": 2, "paths": []},
            {"paths": [["a"]]},
            {"paths": [["a", "unknown"]]},
            {"paths": [list("ab"), list("ab")]},
            {"paths": [["a"] * 9]},
            {"depth": 1, "steps": [read, refusal | {"request": read["request"]}]},
            {"depth": 1, "steps": [read | {"deny": True}]},
            {"depth": 1, "steps": [refusal | {"sources": ["privateLine"]}]},
            {"depth": 1, "steps": [{"id": "a", "request": {}}]},
        ):
            with self.subTest(changes=changes), self.assertRaises(InputError):
                HistoryTrial(base | changes)

    def test_path_and_call_limits_count_cold_controls_per_pass(self):
        ids = [f"s{i}" for i in range(32)]
        steps = [{"id": x, "request": {"key": x}, "deny": True} for x in ids]
        base = plan() | {"steps": steps}
        paths = [list(p) for p in islice(product(ids, repeat=3), 2017)]
        self.assertEqual(len(HistoryTrial(base | {"paths": paths[:-1]}).paths), 2048)
        with self.assertRaises(InputError):
            HistoryTrial(base | {"paths": paths})
        paths = [list(p) for p in islice(product(ids, repeat=4), 1528)]
        self.assertEqual(HistoryTrial(base | {"paths": paths}).calls_per_pass, 6144)
        paths[-1].append(ids[0])
        with self.assertRaises(InputError):
            HistoryTrial(base | {"paths": paths})
        del base["paths"]
        with self.assertRaises(InputError):
            HistoryTrial(base | {"depth": 3})

    def test_plan_limit_counts_utf8_bytes(self):
        source = plan()
        request = source["steps"][0]["request"]
        request["label"] = "界"
        request["label"] += "x" * (256 * 1024 - len(canonical(source)))
        HistoryTrial(source)
        request["label"] += "x"
        with self.assertRaises(InputError):
            HistoryTrial(source)


class HistoryReplayTests(TestCase):
    def setUp(self):
        self.trial = HistoryTrial(plan())
        self.before = self.trial.capture("old", correct)
        self.after = self.trial.capture("new", correct)

    def test_serialized_replay_uses_run_identity_and_redacts_private_inputs_and_results(self):
        def broken():
            return lambda _: ok({"privateField": "privateValue"}, ["privateOther"])

        log = loads(canonical(self.trial.capture("new", broken)))
        self.assertIn(b"privateValue", canonical(log))
        log["runs"].reverse()
        report = self.trial.assess(self.before, log)
        self.assertEqual(report, self.trial.compare(correct, broken, before="old", after="new"))
        self.assertNotIn(b"private", canonical([report, history_findings(report)]))

    def test_replay_rejects_unbound_or_impossible_observations(self):
        changed = plan()
        changed["steps"][0]["expect"]["privateCount"] = 1
        with self.assertRaises(InputError):
            HistoryTrial(changed).assess(self.before, self.after)
        with self.assertRaises(InputError):
            self.trial.assess(self.before, self.before)
        for changes in (
            {"attempt": True},
            {"path": list("ba")},
            {"results": [denied()] * 4},
            {"results": [unavailable(), denied()]},
            {"results": [denied([])]},
            {"results": [observed(ok({}), ["privateLine"])]},
        ):
            with self.subTest(changes=changes), self.assertRaises(InputError):
                log = deepcopy(self.after)
                run(log, "aba").update(changes)
                self.trial.assess(self.before, log)
        self.after["runs"].append(run(self.after, "ab"))
        with self.assertRaises(InputError):
            self.trial.assess(self.before, self.after)

    def test_identical_wrong_builds_fail_and_a_verified_fix_can_pass(self):
        origins = ["privateLine", "privateHeader"]
        for alias, result, issue in (
            ("a", ok({"privateCount": False}, origins), "different"),
            ("a", ok({"privateCount": 0, "extra": 1}, origins), "extra"),
            ("a", ok({}, origins), "missing_fields"),
            ("a", ok({"other": 0}, origins), "fields_changed"),
            ("a", denied(), "unexpected_denial"),
            ("b", ok({}), "unexpected_reply"),
        ):
            with self.subTest(issue=issue):
                old = deepcopy(self.before)
                run(old, alias)["results"] = [result]
                same = old | {"build": "new"}
                report = self.trial.assess(old, same)
                self.assertEqual(report["verdict"], "fail")
                self.assertEqual(history_findings(report)[0]["reply"], issue)
                self.assertEqual(self.trial.assess(old, same, outputs_only=True)["verdict"], "fail")
                self.assertEqual(self.trial.assess(old, self.after)["verdict"], "pass")

    def test_origins_are_sets_and_absent_evidence_differs_from_an_observed_empty_set(self):
        for sources, verdict in (
            (["privateHeader", "privateLine"], "pass"),
            (["privateHeader", "privateOther"], "fail"),
            ([], "fail"),
            (None, "review"),
        ):
            with self.subTest(sources=sources):
                run(self.after, "a")["results"] = [ok({"privateCount": 0}, sources)]
                report = self.trial.assess(self.before, self.after)
                validate_history(report)
                self.assertEqual(report["verdict"], verdict)
                output = self.trial.assess(self.before, self.after, outputs_only=True)
                validate_history(output)
                self.assertEqual(output["verdict"], "pass")

    def test_incomplete_reference_blocks_pass_but_never_masks_a_candidate_failure(self):
        self.before["runs"].remove(run(self.before, "ab"))
        run(self.before, "aba", 2)["results"] = [denied()]
        report = self.trial.assess(self.before, self.after)
        self.assertEqual(report["verdict"], "review")
        self.assertEqual(report["summary"]["before"]["calls"], report["summary"]["scheduled"] - 4)
        warm = next(p for p in report["paths"] if p["path"] == list("aba"))
        self.assertEqual(warm["gate"], "review")
        self.assertEqual(
            [c["reply"] for c in warm["before"][1]], ["unexpected_denial", "missing_call", "skipped"]
        )
        run(self.after, "aba")["results"] = [ok({"privateCount": False}), unavailable()]
        report = self.trial.assess(self.before, self.after)
        self.assertEqual(report["verdict"], "fail")
        self.assertEqual([f["reply"] for f in history_findings(report)], ["different", "unavailable"])

    def test_findings_keep_first_witness_per_prefix_and_put_failures_before_gaps(self):
        run(self.after, "aba", 2)["results"] = [ok({"privateCount": 0}), ok({})]
        run(self.after, "ab")["results"][1] = ok({})
        report = self.trial.assess(self.before, self.after)
        self.assertEqual(history_findings(report, "before"), [])
        findings = history_findings(report)
        self.assertEqual(
            [("".join(f["prefix"]), f["status"]) for f in findings],
            [("ab", "fail"), ("a", "review"), ("aba", "review")],
        )
        first = findings[0]
        self.assertEqual((first["attempt"], first["cold"]), (2, "pass"))
        self.assertEqual(report["paths"][first["path_index"]]["path"], list("aba"))

    def test_public_receipt_rejects_raw_fields_and_inconsistent_decisions(self):
        original = self.trial.assess(self.before, self.after)
        validate_history(original)
        for path, value in (
            (("steps", 0, "request"), {}),
            (("steps", 1, "trace"), True),
            (("paths", 0, "before", 0, 0, "data"), {}),
            (("paths", 0, "after", 0, 0, "origin"), "off"),
            (("paths", 1, "after", 0, 0, "reply"), "match"),
            (("paths", 2, "after", 0, 1, "reply"), "skipped"),
            (("paths", 2, "gate"), "review"),
            (("summary", "before", "cold", "fail"), False),
            (("summary", "scheduled"), 0),
            (("verdict",), "fail"),
        ):
            with self.subTest(path=path):
                report = deepcopy(original)
                cursor = report
                for key in path[:-1]:
                    cursor = cursor[key]
                cursor[path[-1]] = value
                with self.assertRaises(InputError):
                    validate_history(report)
                with self.assertRaises(InputError):
                    history_findings(report)
