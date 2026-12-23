"""Only complete observations of the same scheduled prefix count as evidence."""

from itertools import islice, product
from unittest import TestCase

from rowprobekit import (
    HistoryTrial,
    InputError,
    canonical,
    denied,
    extend_history,
    history_coverage,
    ok,
    unavailable,
)

GOOD = ok({"privateValue": "privateExpected"}, ["privateOrigin"])


def plan(*words):
    steps = []
    # True and 1 must differ on the selected field, [False] and [0] on the fixed fields.
    for alias, value, context in (("z", True, 0), ("d", "privateDenied", 0), ("a", 1, 0), ("b", 2, False)):
        policy = {"deny": True} if alias == "d" else {"expect": GOOD["data"], "sources": GOOD["sources"]}
        request = {"privateAxis": value, "privateContext": [context]}
        steps.append({"id": alias, "request": request, **policy})
    return {
        "format": "rowprobekit/history-plan-v1",
        "name": "local",
        "steps": steps,
        "paths": [list(word) for word in words],
    }


def reader():
    return lambda request: denied() if request["privateAxis"] == "privateDenied" else GOOD


def events(log, word, attempt):
    return next(r["results"] for r in log["runs"] if r["path"] == list(word) and r["attempt"] == attempt)


class HistoryCoverageTests(TestCase):
    def test_counts_distinct_initial_prefixes_only_and_uses_step_order(self):
        trial = HistoryTrial(plan("zzad", "zza", "zaz", "bzda", "dz", "ad", "db"))
        expected = {
            "reuse": (3, 1, "aa"),
            "switch": (6, 2, "zb"),
            "repeat": (6, 1, "zzb"),
            "return": (6, 1, "zbz"),
            "revoke": (3, 1, "zd"),
            "restore": (3, 2, "da"),
        }
        for document, reported in (
            (trial, False),
            (trial.plan, False),
            (trial.compare(reader, reader), True),
        ):
            coverage = history_coverage(document)
            self.assertEqual(
                coverage,
                {
                    "format": "rowprobekit/history-coverage-v1",
                    "suite": "local",
                    "plan_sha256": trial.digest,
                    "from_report": reported,
                    "restricted": False,
                    "calls_per_pass": 24,
                    "families": {
                        family: {
                            "total": total,
                            "scheduled": count,
                            "observed": count if reported else None,
                            "missing": list(missing),
                            "uncertain": None,
                        }
                        for family, (total, count, missing) in expected.items()
                    },
                },
            )

    def test_never_stitches_partial_evidence_across_paths_sides_or_passes(self):
        trial = HistoryTrial(plan("zaz", "zad", "zab", "az", "zd", "dz"))
        before, after = trial.capture("old", reader), trial.capture("new", reader)
        events(before, "zaz", 2)[1:] = [unavailable()]
        events(after, "zad", 1)[1:] = []  # Missing second call, third skipped.
        events(after, "zab", 2)[0] = ok({"privateValue": "privateWrong"})  # Definite fail, origin missing.
        events(after, "az", 1)[1] = ok(GOOD["data"], ["privateWrongOrigin"])
        events(before, "zd", 2)[1] = ok({})
        events(after, "dz", 1)[1] = denied()
        report = trial.assess(before, after)
        self.assertEqual(report["verdict"], "fail")
        families = history_coverage(report)["families"]
        self.assertEqual(
            families["switch"],
            {"total": 6, "scheduled": 2, "observed": 1, "missing": list("zb"), "uncertain": list("za")},
        )
        for family in ("revoke", "restore"):
            self.assertEqual(families[family]["observed"], 1)
        self.assertNotIn(b"private", canonical(families))
        output = history_coverage(trial.assess(before, after, outputs_only=True))
        self.assertEqual(output["families"]["switch"]["observed"], 2)

        # One complete witness for za suffices, even when that path stops at the next call.
        events(before, "zaz", 2)[1:] = [GOOD, unavailable()]
        families = history_coverage(trial.assess(before, after))["families"]
        self.assertEqual(families["switch"]["observed"], 2)
        self.assertIsNone(families["switch"]["uncertain"])
        self.assertEqual(families["return"]["uncertain"], list("zaz"))

    def test_vary_requires_one_strict_json_difference_and_redacts_the_field(self):
        trial = HistoryTrial(plan("bza", "zda", "dzz", "bbb", "zad"))
        coverage = history_coverage(trial.plan, vary="privateAxis")
        self.assertIs(coverage["restricted"], True)
        self.assertNotIn(b"private", canonical(coverage))
        for family, additions in {
            "reuse": (),
            "switch": ("az",),
            "repeat": ("zza", "aaz"),
            "return": ("zaz", "aza"),
            "revoke": ("ad",),
            "restore": ("da",),
        }.items():
            with self.subTest(family=family):
                stats = coverage["families"][family]
                self.assertEqual(stats["total"], 0 if family == "reuse" else 2)
                self.assertEqual(stats["scheduled"], stats["total"] - len(additions))
                self.assertEqual(stats["missing"], list(additions[0]) if additions else None)
                result = extend_history(trial, family=family, budget=6144, vary="privateAxis")
                self.assertEqual(result.paths, trial.paths + tuple(map(tuple, additions)))
                full = history_coverage(result, vary="privateAxis")["families"][family]
                self.assertEqual(full["scheduled"], full["total"])
                self.assertIsNone(full["missing"])

    def test_invalid_inputs_and_inconsistent_receipts_are_rejected(self):
        trial = HistoryTrial(plan("za"))
        report = trial.compare(reader, reader)
        partial = trial.plan
        del partial["steps"][1]["request"]["privateAxis"]
        for document, vary in (
            (report, "privateAxis"),
            (partial, "privateAxis"),
            (trial, ["privateAxis"]),
            (trial, "privateContext.0"),
            (report | {"summary": {}}, None),
            (report | {"privateRaw": True}, None),
            (plan("za", "za"), None),
            (trial.capture("log", reader), None),
            (None, None),
        ):
            with self.assertRaises(InputError) as error:
                history_coverage(document, vary=vary)
            self.assertNotRegex(str(error.exception), r"private[A-Z]")
        for budget in (-1, 6145, True, 1.5, "3"):
            with self.subTest(budget=budget), self.assertRaises(InputError):
                extend_history(trial, family="return", budget=budget)
        for family, vary in (("privateUnknown", None), ([], None), ("reuse", "privateMissing")):
            with self.assertRaises(InputError) as error:
                extend_history(trial, family=family, budget=0, vary=vary)
            self.assertNotRegex(str(error.exception), r"private[A-Z]")
        with self.assertRaises(InputError):
            extend_history(trial.plan, family="switch", budget=2)


class HistoryExtensionTests(TestCase):
    def test_depth_is_preserved_on_no_op_and_expanded_once_when_appending(self):
        original = plan()
        del original["paths"]
        original["depth"] = 2
        trial = HistoryTrial(original)
        for family, budget in (("reuse", 6144), ("return", 0), ("return", 2)):
            self.assertEqual(extend_history(trial, family=family, budget=budget).plan, original)
        grown = extend_history(trial, family="return", budget=7)
        self.assertIsInstance(grown, HistoryTrial)
        self.assertEqual(grown.paths, trial.paths + (tuple("zaz"), tuple("zbz")))
        self.assertEqual(grown.calls_per_pass, trial.calls_per_pass + 6)
        self.assertEqual(grown.digest, extend_history(trial, family="return", budget=7).digest)
        self.assertEqual(grown.plan["steps"], original["steps"])
        self.assertEqual(grown.plan["name"], original["name"])
        self.assertEqual(trial.plan, original)
        again = extend_history(grown, family="return", budget=3)
        self.assertEqual(again.paths, grown.paths + (tuple("aza"),))

    def test_global_limits_include_cold_controls_and_stop_at_the_last_fitting_path(self):
        base = plan()
        ids = [f"x{i}" for i in range(14)]
        base["steps"].extend({"id": x, "request": {"privateId": x}, "deny": True} for x in ids)
        for width, count in ((3, 2048 - 18 - 1), (4, (6144 - 18 - 2) // 4)):
            with self.subTest(width=width):
                paths = [list(p) for p in islice(product(ids, repeat=width), count)]
                trial = HistoryTrial(base | {"paths": paths})
                grown = extend_history(trial, family="switch", budget=6144)
                self.assertEqual(grown.paths, trial.paths + (tuple("za"),))
                self.assertEqual(extend_history(grown, family="switch", budget=2).digest, grown.digest)

    def test_plan_byte_limit_counts_utf8_and_retains_the_fitting_addition(self):
        target = plan("za")
        request = target["steps"][0]["request"]
        request["padding"] = "界"
        request["padding"] += "x" * (256 * 1024 - len(canonical(target)))
        trial = HistoryTrial(target | {"paths": []})
        self.assertEqual(extend_history(trial, family="switch", budget=6).plan, target)
