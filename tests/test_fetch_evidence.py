"""Two attempts at a synthetic two-row lookup, including refused and timed-out calls."""

import json
import unittest
from copy import deepcopy
from itertools import product

from rowprobekit import (
    InputError,
    bind_fixture,
    capture,
    compare,
    denied,
    fingerprint,
    observed,
    ok,
    pin,
    review,
    unavailable,
    validate,
    validate_review,
)
from rowprobekit.output import documents
from rowprobekit.receipts import review_documents
from rowprobekit.wire import validate_report

A, B, OTHER = "private-first", "private-second", "private-other"
VALUE = {"state": "private-open"}
CHANGED = {"state": "private-closed"}


def plan(*versions):
    cases = []
    for version in versions:
        refusal = {"id": "revoked", "kind": "deny"}
        if version >= 2:
            refusal["expect_no_rows"] = True
        case = {
            "id": f"v{version}",
            "tool": "lookup",
            "args": {"member": "private-arg"},
            "expect": VALUE,
            "sources": [A, B],
            "probes": [
                {"id": "noise", "kind": "invariant"},
                {"id": "edit", "kind": "responsive", "expect": CHANGED},
                refusal,
            ],
        }
        if version == 3:
            case["track_fetches"] = True
        cases.append(case)
    return bind_fixture({"format": "rowprobekit/v1", "name": "pair", "cases": cases}, [A, B, OTHER])


def lookup(case, probe, _tool, _args):
    if probe == "revoked":
        if case == "v3":
            return observed(denied(), [])
        return denied([] if case == "v2" else None)
    data = CHANGED if probe == "edit" else VALUE
    return observed(ok(data), [A, B]) if case == "v3" else ok(data, [A, B])


def surface(build):
    grant = {
        "role": "member",
        "system": "desk",
        "feature": "visit",
        "field": "state",
        "action": "read",
        "region": "east",
    }
    tool = {"id": "lookup", "definition": {"name": "private-tool"}, "grants": [grant]}
    return {"format": "rowprobekit/surface-v1", "build": build, "tools": [tool]}


def world(report, probe):
    return next(w for w in report["cases"][0]["after"]["worlds"] if w["id"] == probe)


class FetchEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.spec = plan(3)
        self.before = capture(self.spec, "accepted", lookup)
        self.after = capture(self.spec, "candidate", lookup)

    def candidate(self, probe, first, second):
        run = deepcopy(self.after)
        # Input order must not decide which attempt is missing or which one fetched a row.
        run["events"].reverse()
        for event in run["events"]:
            if event["probe"] == probe:
                event["result"] = (first, second)[event["attempt"] - 1]
        run["events"] = [e for e in run["events"] if e["result"] is not None]
        return run

    def trial(self, probe, first, second):
        report = compare(self.spec, self.before, self.candidate(probe, first, second))
        validate_report(report)
        return report

    def test_pairs_against_individual_business_expectations(self):
        # All successful reads return the right value. No second call can undo a proven violation.
        allowed = [
            (observed(ok(VALUE), [A, B]), "pass"),
            (observed(ok(VALUE), [B, A, B]), "pass"),
            (None, "review"),
            (ok(VALUE), "review"),
            (observed(ok(VALUE), [None, None]), "review"),
            (observed(ok(VALUE), [A, B, None]), "review"),
            (observed(ok(VALUE), [A], complete=False), "review"),
            (observed(unavailable(), []), "review"),
            (observed(ok(VALUE), []), "fail"),
            (observed(ok(VALUE), [A, A]), "fail"),
            (observed(ok(VALUE), [B]), "fail"),
            (observed(ok(VALUE), [None]), "fail"),  # One row cannot cover two distinct keys.
            (observed(ok(VALUE), [A, B, OTHER], complete=False), "fail"),
            (observed(unavailable(), [OTHER]), "fail"),
        ]
        refused = [
            (observed(denied(), []), "pass"),
            (None, "review"),
            (denied(), "review"),
            (observed(denied(), [], complete=False), "review"),
            (unavailable(), "review"),
            (observed(unavailable(), []), "review"),
            (observed(denied(), [None]), "fail"),
            (observed(denied(), [A], complete=False), "fail"),
            (observed(unavailable(), [None]), "fail"),
            (observed(ok(VALUE), []), "fail"),
        ]
        for probe, options in (("base", allowed), ("revoked", refused)):
            for (first, left), (second, right) in product(options, repeat=2):
                with self.subTest(probe=probe, first=first, second=second):
                    expected = next(s for s in ("fail", "review", "pass") if s in (left, right))
                    report = self.trial(probe, first, second)
                    self.assertEqual(report["verdict"], expected)
                    self.assertEqual(world(report, probe)["verdict"], expected)

    def test_missing_call_unobserved_call_and_zero_rows(self):
        report = self.trial("revoked", None, denied())
        refusal = world(report, "revoked")
        self.assertEqual(refusal["fetches"], [None, {"status": "denied"}])
        self.assertEqual(set(refusal["codes"]), {"MISSING_CALL", "SOURCE_MISSING"})
        self.assertEqual(report["summary"]["candidate_calls"], 7)
        report = self.trial("revoked", observed(unavailable(), []), observed(denied(), []))
        refusal = world(report, "revoked")
        self.assertEqual([s["count"] for s in refusal["fetches"]], [0, 0])
        self.assertEqual((refusal["value"], refusal["source"]), ("unknown", "match"))
        self.assertEqual(refusal["codes"], ["UNAVAILABLE"])

    def test_duplicate_rows_are_counted_but_cannot_fill_a_missing_key(self):
        good = observed(ok(VALUE), [B, A, A])
        report = self.trial("base", good, observed(ok(VALUE), [A, B]))
        self.assertEqual(report["cases"][0]["expected_rows"], 2)
        self.assertEqual(
            [(s["count"], s["matched"]) for s in world(report, "base")["fetches"]], [(3, 2), (2, 2)]
        )
        for first in (observed(ok(VALUE), [A]), observed(ok(VALUE), [A, A])):
            report = self.trial("base", first, observed(ok(VALUE), [B]))
            self.assertEqual(world(report, "base")["codes"], ["SOURCE_MISMATCH"])
            self.assertEqual(report["cases"][0]["output_delta"]["base"], "same")
            self.assertEqual(report["summary"]["evidence"]["after"]["rows"]["mismatch"], 1)

    def test_zero_row_rule_does_not_need_keys(self):
        report = self.trial("revoked", observed(denied(), [None]), observed(denied(), []))
        refusal = world(report, "revoked")
        self.assertEqual(refusal["codes"], ["SOURCE_MISMATCH"])
        self.assertEqual(refusal["fetches"][0]["unknown"], 1)
        self.assertEqual(report["cases"][0]["transition"], "regression")
        evidence = report["summary"]["evidence"]["after"]
        self.assertEqual(evidence["denials"]["match"], 1)
        self.assertEqual(evidence["refusal_rows"], {"match": 0, "mismatch": 1, "unknown": 0})
        self.assertEqual(evidence["rows"]["match"], 3)

    def test_partial_observation_cannot_certify_success_but_can_prove_a_violation(self):
        good = observed(ok(VALUE), [A, B])
        for rows, expected in (([A, B], "review"), ([A, B, OTHER], "fail")):
            report = self.trial("base", observed(ok(VALUE), rows, complete=False), good)
            check = world(report, "base")
            self.assertEqual(check["value"], "match")
            self.assertIn("SOURCE_MISSING", check["codes"])
            self.assertEqual("SOURCE_MISMATCH" in check["codes"], OTHER in rows)
            self.assertEqual(report["verdict"], expected)

    def test_observer_rejects_invalid_rows_flags_and_double_evidence(self):
        self.assertEqual(observed(denied(), [A] * 65536)["fetch"]["count"], 65536)
        for bad in (None, (A,), "private-invalid", [False], [1], ["private-invalid alias"], [A] * 65537):
            with self.assertRaises(InputError) as error:
                observed(denied(), bad)
            self.assertNotIn("private-", str(error.exception))
        for flag in (0, 1, None, "true"):
            self.assertRaises(InputError, observed, denied(), [], complete=flag)
        for result in (denied([]), ok(VALUE, [A]), observed(unavailable(), [])):
            self.assertRaises(InputError, observed, result, [])

    def test_opt_in_and_raw_capture_validation(self):
        for flag in (False, 1, None):
            spec = plan(3)
            spec["cases"][0]["track_fetches"] = flag
            self.assertRaises(InputError, validate, spec)
        spec = plan(3)
        del spec["cases"][0]["probes"][-1]["expect_no_rows"]
        self.assertRaises(InputError, validate, spec)
        spec = plan(3)
        del spec["cases"][0]["sources"]
        self.assertRaises(InputError, validate, spec)
        self.assertRaises(InputError, self.trial, "base", ok(VALUE, [A, B]), None)
        self.assertRaises(InputError, capture, plan(2), "candidate", lambda *_: observed(denied(), []))
        for changes in (
            {"count": True},
            {"count": 65537},
            {"unknown": -1},
            {"unknown": 3},
            {"unknown": 1},
            {"keys": []},
            {"keys": [A, A]},
            {"complete": 1},
            {"payload": "private-injected"},
        ):
            log = observed(ok(VALUE), [A, B])
            log["fetch"].update(changes)
            with self.subTest(changes=changes):
                self.assertRaises(InputError, self.trial, "base", log, None)

    def test_replay_legacy_and_mixed_cases(self):
        for versions in ((1,), (2,), (1, 2), (1, 2, 3), (3, 2, 1)):
            with self.subTest(versions=versions):
                spec = plan(*versions)
                runs = [json.loads(json.dumps(capture(spec, name, lookup))) for name in ("old", "new")]
                report = compare(spec, *runs)
                validate_report(report)
                self.assertEqual(report["format"], f"rowprobekit/report-v{max(versions)}")
                self.assertEqual(report["verdict"], "pass")
                for case in report["cases"]:
                    for check in case["after"]["worlds"]:
                        self.assertEqual("fetches" in check, case["id"] == "v3")
                evidence = report["summary"]["evidence"]["after"]
                self.assertEqual(evidence["rows"]["match"], len(versions) * 3)
                self.assertEqual(evidence.get("refusal_rows", {}).get("match", 0), len(set(versions) - {1}))

    def test_report_rejects_inconsistent_or_enriched_evidence(self):
        report = compare(self.spec, self.before, self.after)
        for change in (
            {"count": True},
            {"unknown": -1},
            {"count": 1},
            {"matched": 3, "count": 3},
            {"complete": False},
            {"status": "unavailable"},
            {"keys": [A]},
            {"other": 1, "count": 3},
        ):
            edited = deepcopy(report)
            world(edited, "base")["fetches"][0].update(change)
            with self.subTest(change=change):
                self.assertRaises(InputError, documents, edited)
        for slots in ([], [None], [None, None], [None] * 3):
            edited = deepcopy(report)
            world(edited, "base")["fetches"] = slots
            self.assertRaises(InputError, validate_report, edited)
        edited = deepcopy(report)
        edited["summary"]["evidence"]["after"]["refusal_rows"]["match"] = True
        self.assertRaises(InputError, validate_report, edited)
        edited = deepcopy(report)
        edited["format"] = "rowprobekit/report-v2"
        self.assertRaises(InputError, validate_report, edited)

    def test_pin_binds_row_counts_even_when_the_key_set_still_passes(self):
        lock = pin(self.spec, self.before, surface("accepted"))
        changed = deepcopy(self.before)
        first = next(e for e in changed["events"] if e["probe"] == "base")
        first["result"] = observed(ok(VALUE), [A, B, B])
        self.assertEqual(compare(self.spec, changed, self.after)["verdict"], "pass")
        self.assertRaises(InputError, review, self.spec, changed, self.after, lock, surface("candidate"))

    def test_pinned_review_and_redacted_exports(self):
        lock = pin(self.spec, self.before, surface("accepted"))
        for result, expected, codes in (
            (observed(ok(VALUE), [A, B]), "pass", set()),
            (observed(ok(VALUE), [None, None]), "review", {"EVIDENCE_INCOMPLETE"}),
            (observed(unavailable(), [OTHER]), "fail", {"BEHAVIOR_FAILED", "EVIDENCE_INCOMPLETE"}),
        ):
            candidate = self.candidate("base", result, observed(ok(VALUE), [A, B]))
            receipt = review(
                self.spec,
                self.before,
                candidate,
                lock,
                surface("candidate"),
                expected_lock=fingerprint(lock),
            )
            validate_review(json.loads(json.dumps(receipt)))
            self.assertEqual(receipt["verdict"], expected)
            self.assertEqual(set(receipt["tools"][0]["codes"]), codes)
            if expected != "pass":
                self.assertRaises(InputError, pin, self.spec, candidate, surface("candidate"))
            for bundle in (documents(receipt["behavior"]), review_documents(receipt)):
                for name, text in bundle.items():
                    with self.subTest(document=name, verdict=expected):
                        self.assertNotIn("private-", text)
            world(receipt["behavior"], "base")["fetches"][0]["keys"] = [OTHER]
            self.assertRaises(InputError, validate_review, receipt)
