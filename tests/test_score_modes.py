"""Compare both history scoring modes on the exact same private observations."""

from copy import deepcopy
from unittest import TestCase
from unittest.mock import call, patch

from rowprobekit import HistoryTrial, InputError, canonical, denied, ok, unavailable, validate_history
from rowprobekit.history import observation
from rowprobekit.history_spec import PLAN


def _factory():
    def read(request):
        key = request["privateKey"]
        return denied() if key == "x" else ok({"privateValue": 0}, ["private_" + key])

    return read


def _run(log, path="aabx", attempt=2):
    return next(r for r in log["runs"] if r["path"] == list(path) and r["attempt"] == attempt)


def _containers(value):
    if isinstance(value, (dict, list)):
        yield id(value)
        for item in value.values() if isinstance(value, dict) else value:
            yield from _containers(item)


class ScoreModeTests(TestCase):
    def setUp(self):
        self.trial = HistoryTrial(
            {
                "format": PLAN,
                "name": "orders",
                "steps": [
                    {
                        "id": key,
                        "request": {"privateKey": key},
                        "expect": {"privateValue": 0},
                        "sources": ["private_" + key],
                    }
                    for key in ("a", "b")
                ]
                + [{"id": "x", "request": {"privateKey": "x"}, "deny": True}],
                "paths": [list("ab"), list("aabx")],
            }
        )
        self.old = self.trial.capture("old", _factory)
        self.new = self.trial.capture("new", _factory)

    def check_modes(self, old, new, full, reply):
        original = canonical([old, new])
        expected = {
            "full": self.trial.assess(old, new),
            "reply": self.trial.assess(old, new, outputs_only=True),
        }
        scores = self.trial.assess_both(old, new)
        self.assertEqual(canonical(scores), canonical(expected))
        self.assertEqual(canonical([old, new]), original)
        self.assertNotIn(b"private", canonical(scores))
        for mode, verdict in (("full", full), ("reply", reply)):
            validate_history(scores[mode])
            self.assertEqual(scores[mode]["verdict"], verdict)
        return scores

    def test_validates_each_log_and_observation_just_once(self):
        self.new["runs"].reverse()
        with (
            patch.object(self.trial, "_index", wraps=self.trial._index) as index,
            patch("rowprobekit.history.observation", wraps=observation) as validate,
        ):
            scores = self.trial.assess_both(self.old, self.new)
        self.assertEqual(index.call_args_list, [call(self.old), call(self.new)])
        self.assertEqual(validate.call_count, 4 * self.trial.calls_per_pass)
        self.assertEqual(scores, self.check_modes(self.old, self.new, "pass", "pass"))

    def test_no_mutable_objects_shared_by_reports_or_captures(self):
        scores = self.check_modes(self.old, self.new, "pass", "pass")
        self.assertTrue(set(_containers(scores["full"])).isdisjoint(_containers(scores["reply"])))
        self.assertTrue(set(_containers(scores)).isdisjoint(_containers([self.old, self.new])))

    def test_late_repeated_reads_distinguish_missing_and_wrong_origins_from_changed_replies(self):
        for sources, verdict, origin in (
            (["private_a"], "fail", "different"),
            ([], "fail", "different"),
            (None, "review", "missing"),
        ):
            with self.subTest(sources=sources):
                new = deepcopy(self.new)
                _run(new)["results"][2] = ok({"privateValue": 0}, sources)
                scores = self.check_modes(self.old, new, verdict, "pass")
                full = scores["full"]["paths"][-1]
                self.assertEqual(full["after"][0][2], {"reply": "match", "origin": "match"})
                self.assertEqual(full["after"][1][2], {"reply": "match", "origin": origin})
                self.assertEqual(scores["reply"]["paths"][-1]["after"][1][2]["origin"], "off")
                self.assertEqual(scores["full"]["summary"]["after"]["all"][verdict], 1)
                self.assertEqual(scores["reply"]["summary"]["after"]["all"][verdict], 0)

    def test_missing_reference_origin_alone_blocks_only_the_full_gate(self):
        del _run(self.old, "a")["results"][0]["sources"]
        scores = self.check_modes(self.old, self.new, "review", "pass")
        for mode, gate, gaps in (("full", "review", 1), ("reply", "pass", 0)):
            report = scores[mode]
            self.assertEqual(report["paths"][0]["gate"], gate)
            self.assertEqual(report["summary"]["before"]["cold"]["review"], gaps)
            self.assertEqual(report["summary"]["after"]["cold"]["review"], 0)
        _run(self.new, "a")["results"][0] = ok({"privateValue": False})
        self.check_modes(self.old, self.new, "fail", "fail")

    def test_origin_failure_with_a_later_interruption_becomes_review_not_pass(self):
        results = _run(self.new)["results"]
        results[1:] = [ok({"privateValue": 0}, ["private_b"]), unavailable()]
        scores = self.check_modes(self.old, self.new, "fail", "review")
        for mode, gate in (("full", "fail"), ("reply", "review")):
            warm = scores[mode]["paths"][-1]
            self.assertEqual(warm["gate"], gate)
            self.assertEqual(
                [c["reply"] for c in warm["after"][1]], ["match", "match", "unavailable", "skipped"]
            )

    def test_body_and_refusal_failures_survive_removing_origins(self):
        for pos, result, issue in (
            (2, ok({"privateValue": False}), "different"),
            (2, ok({}), "missing_fields"),
            (2, ok({"privateValue": 0, "privateExtra": 9}), "extra"),
            (2, ok({"privateExtra": 9}), "fields_changed"),
            (1, denied(), "unexpected_denial"),
            (3, ok({}), "unexpected_reply"),
        ):
            with self.subTest(issue=issue):
                new = deepcopy(self.new)
                _run(new)["results"][pos] = result
                for report in self.check_modes(self.old, new, "fail", "fail").values():
                    self.assertEqual(report["paths"][-1]["after"][1][pos]["reply"], issue)

    def test_second_pass_gaps_and_interrupted_tails_still_require_review(self):
        for side in ("before", "after"):
            for gap, count, expected in (
                ("missing", 0, ["missing_call", "skipped", "skipped", "skipped"]),
                ("truncated", 1, ["match", "missing_call", "skipped", "skipped"]),
                ("interrupted", 2, ["match", "unavailable", "skipped", "skipped"]),
            ):
                with self.subTest(side=side, gap=gap):
                    old, new = deepcopy(self.old), deepcopy(self.new)
                    log = old if side == "before" else new
                    run = _run(log)
                    if gap == "missing":
                        log["runs"].remove(run)
                    else:
                        run["results"][1:] = [] if gap == "truncated" else [unavailable()]
                    for report in self.check_modes(old, new, "review", "review").values():
                        row = report["paths"][-1][side][1]
                        self.assertEqual([cell["reply"] for cell in row], expected)
                        self.assertEqual(
                            report["summary"][side]["calls"], 2 * self.trial.calls_per_pass - 4 + count
                        )

    def test_rejects_duplicate_runs_wrong_plan_same_build_and_impossible_tails(self):
        duplicate = self.new | {"runs": self.new["runs"] + [_run(self.new)]}
        invalid = deepcopy(self.new)
        _run(invalid)["results"][0] = unavailable()
        for old, new in (
            (self.old, duplicate),
            (duplicate, self.old),
            (self.old, self.new | {"plan_sha256": "f" * 64}),
            (self.old, self.old),
            (self.old, invalid),
        ):
            with self.assertRaises(InputError) as error:
                self.trial.assess_both(old, new)
            self.assertNotIn("private", str(error.exception))
