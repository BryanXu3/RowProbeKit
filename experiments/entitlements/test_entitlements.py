"""Checks of the exercise harness. The fixture here is separate from the scored plan."""

import unittest
from copy import deepcopy

from experiments.entitlements import replay


def example():
    request = {key: key for key in replay.FIELDS}
    grant = {**request, "active": True, "role": "support"}
    initial = {"grant": grant}
    return [
        {
            "id": "unit",
            "rows": initial,
            "request": request,
            "covered": True,
            "probes": [
                {
                    "id": "extra",
                    "kind": "invariant",
                    "rows": {**initial, "ignored": {**grant, "active": False}},
                },
                {"id": "off", "kind": "responsive", "rows": {}},
                {"id": "closed", "kind": "deny", "rows": deepcopy(initial)},
            ],
        }
    ]


class EntitlementStudy(unittest.TestCase):
    def test_no_grant_and_no_reviewer_are_distinct(self):
        row = example()[0]
        self.assertEqual(replay.reference({}, row["request"], True), {"covered": False})
        self.assertIsNone(replay.reference(row["rows"], row["request"], False))
        grant = row["rows"]["grant"]
        parts = {"a": {**grant, "action": "other"}, "b": {**grant, "field": "other"}}
        self.assertEqual(replay.reference(parts, row["request"], True), {"covered": False})
        self.assertEqual(
            replay.reference({**parts, "full": grant}, row["request"], True), {"covered": True}
        )

    def test_later_conditions_can_only_add_evidence(self):
        def always_open(_rows, _request, active):
            return {"covered": True} if active else None

        def ignore_withdrawal(rows, req, _active):
            return replay.reference(rows, req, True)

        variants = {
            "first": lambda *_: None,
            "second": always_open,
            "third": ignore_withdrawal,
            "clean": replay.reference,
        }
        _, _, reports, scored = replay.evaluate(example(), variants)
        self.assertEqual(reports["clean"]["verdict"], "pass")
        self.assertEqual(
            reports["third"]["cases"][0]["after"]["findings"],
            [{"code": "DENIAL_NOT_ENFORCED", "probe": "closed"}],
        )
        for key, pattern in {
            "first": [1, 1, 1],
            "second": [0, 1, 1],
            "third": [0, 0, 1],
            "clean": [0, 0, 0],
        }.items():
            self.assertEqual([int(scored[key]["flagged"][k]) for k in replay.LEVELS], pattern)

    def test_contradictory_plan_or_invalid_channel_stops_the_study(self):
        wrong = example()
        wrong[0]["covered"] = False
        with self.assertRaises(ValueError):
            replay.prepare(wrong)
        different = example()
        different[0]["probes"][-1]["rows"] = {}
        with self.assertRaises(ValueError):
            replay.prepare(different)
        with self.assertRaises(ValueError):
            replay.invoke(lambda *_: {"covered": 1}, {}, {}, True)
        with self.assertRaises(ValueError):
            replay.invoke(lambda *_: {"covered": False, "note": "unexpected"}, {}, {}, True)

    def test_frozen_decisions_and_retrospective_stay_separate(self):
        from experiments.entitlements.followup import study

        original, reports = replay.experiment()
        self.assertEqual(original["recorded_calls"], 528)
        self.assertEqual(original["witnesses_repeated_in_schedule"], [])
        self.assertEqual(original["scores"]["complete"]["fault"], ["v01", "v02", "v04", "v06", "v07"])
        self.assertEqual(original["scores"]["complete"]["control"], [])
        extra = study()
        self.assertEqual(extra["standard"]["conditions"], 57)
        self.assertEqual(extra["literal"]["conditions"], 96)
        self.assertEqual(extra["literal"]["flagged"]["control"], [])
        for v in ("v05", "v09", "v10"):
            self.assertEqual(reports[v]["verdict"], "pass")
            self.assertTrue(extra["literal"]["issues"][v])
        self.assertFalse(extra["standard"]["issues"]["v05"])
        self.assertFalse(extra["standard"]["issues"]["v09"])
        self.assertTrue(extra["standard"]["issues"]["v10"])

    def test_finite_domain_really_exhausts_two_roles_and_two_rows(self):
        from experiments.entitlements.universe import evaluate

        result = evaluate()
        self.assertEqual(result["inputs_per_version"], 2 * (1 + 256 + 256**2))
        # Two fully matching roles out of 256 possible rows. Subtract the
        # ordered two-row tables in which neither row can authorize access.
        self.assertEqual(result["covered_tables"], 2 + 256**2 - 254**2)
        counts = {v: sum(counts.values()) for v, counts in result["disagreements"].items()}
        self.assertEqual(counts["v04"], 2**2)
        self.assertEqual(counts["v06"], 1 + 256 + 256**2)
        self.assertEqual({v for v, c in counts.items() if c == 0}, {"v03", "v05", "v08", "v09"})

    def test_walkthrough_matches_the_real_decisions(self):
        from experiments.entitlements.showcase import evaluate

        for mode, failing in (
            ("roles-merged", "base"),
            ("reviewer-lost", "withdrawn"),
            ("grant-fixed", None),
        ):
            report, display = evaluate(mode)
            self.assertEqual(report["verdict"], "fail" if failing else "pass")
            self.assertEqual(display["base"]["expected"], "missing")
            self.assertEqual(display["complete"]["expected"], "covered")
            self.assertEqual(display["withdrawn"]["expected"], "denied")
            for row in report["cases"][0]["after"]["worlds"]:
                values = display[row["id"]]
                self.assertEqual(values["returned"] != values["expected"], row["id"] == failing)
                self.assertEqual(row["verdict"] == "fail", row["id"] == failing)
