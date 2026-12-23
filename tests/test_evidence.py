"""Regression checks for incomplete repeats, independent evidence and export boundaries."""

import unittest

from rowprobekit import InputError, capture, check_pair, compare, denied, ok, unavailable
from rowprobekit.output import documents


def payload(tier):
    return {"profiles": [{"tier": f"Synthetic{tier}42"}]}


def recordings(*, audited=True):
    case = {
        "id": "lookup",
        "tool": "membership",
        "args": {"ticket": "SyntheticArg42"},
        "expect": payload("Silver"),
        "probes": [
            {"id": "neighbor", "kind": "invariant"},
            {"id": "buyer", "kind": "responsive", "expect": payload("Gold")},
            {"id": "cutoff", "kind": "deny"},
        ],
    }
    if audited:
        case["sources"] = ["SyntheticRow42"]
    spec = {"format": "rowprobekit/v1", "name": "orders", "cases": [case]}

    def observe(_case, probe, _tool, _args):
        if probe == "cutoff":
            return denied()
        return ok(payload("Gold" if probe == "buyer" else "Silver"), ["SyntheticRow42"])

    return spec, capture(spec, "old", observe), capture(spec, "new", observe)


def event(run, probe, attempt=1):
    return next(e for e in run["events"] if (e["probe"], e["attempt"]) == (probe, attempt))


class EvidenceTests(unittest.TestCase):
    def test_baseline_failure_cannot_hide_incomplete_evidence(self):
        spec, old, new = recordings()
        event(old, "buyer", 2)["result"] = unavailable()
        self.assertEqual(compare(spec, old, new)["verdict"], "review")
        for attempt in (1, 2):
            event(old, "cutoff", attempt)["result"] = ok(payload("Silver"))
        report = compare(spec, old, new)
        case = report["cases"][0]
        self.assertEqual(case["before"]["verdict"], "fail")
        self.assertEqual((report["verdict"], case["transition"]), ("review", "unresolved"))

    def test_missing_source_does_not_erase_repeatable_output_error(self):
        spec, old, new = recordings()
        event(new, "neighbor", 1)["result"] = ok(payload("Gold"))
        event(new, "neighbor", 2)["result"] = ok(payload("Gold"), ["SyntheticRow42"])
        report = compare(spec, old, new)
        case = report["cases"][0]
        self.assertEqual(report["verdict"], "fail")
        self.assertEqual(case["output_delta"]["neighbor"], "changed")
        codes = {f["code"] for f in case["after"]["findings"]}
        self.assertEqual(codes, {"INVARIANT_CHANGED", "SOURCE_MISSING"})

    def test_optional_sources_do_not_change_output_stability(self):
        spec, old, new = recordings(audited=False)
        event(new, "base", 1)["result"]["sources"] = ["SyntheticRow99"]
        report = compare(spec, old, new)
        self.assertEqual(report["verdict"], "pass")
        self.assertEqual(report["cases"][0]["output_delta"]["base"], "same")

    def test_one_nested_extra_field_is_actionable(self):
        spec, old, new = recordings()
        event(new, "neighbor")["result"]["data"]["profiles"][0]["note"] = "SyntheticDetail"
        report = compare(spec, old, new)
        self.assertEqual(report["verdict"], "fail")
        findings = report["cases"][0]["after"]["findings"]
        self.assertIn({"probe": "neighbor", "code": "EXTRA_FIELDS"}, findings)
        self.assertNotIn({"probe": "neighbor", "code": "INVARIANT_CHANGED"}, findings)

    def test_missing_repeat_prevents_a_clean_verdict(self):
        spec, old, new = recordings()
        new["events"].remove(event(new, "buyer", 2))
        report = compare(spec, old, new)
        case = report["cases"][0]
        self.assertEqual((report["verdict"], case["transition"]), ("review", "unresolved"))
        self.assertEqual(case["output_delta"]["buyer"], "unknown")
        self.assertIn({"probe": "buyer", "code": "MISSING_CALL"}, case["after"]["findings"])

    def test_two_observations_against_handwritten_outcomes(self):
        silver = ok(payload("Silver"), ["SyntheticRow42"])
        extra_row = ok(payload("Silver"), ["SyntheticRow42", "SyntheticRow99"])
        # Probe, first result, repeat, expected gate, expected finding.
        for probe, first, second, gate, code in (
            ("base", silver, silver, "pass", None),
            ("base", silver, ok(payload("Silver")), "review", "SOURCE_MISSING"),
            ("base", silver, extra_row, "fail", "SOURCE_MISMATCH"),
            ("buyer", silver, silver, "fail", "RESPONSIVE_STUCK"),
            ("cutoff", denied(), unavailable(), "review", "UNAVAILABLE"),
            ("cutoff", silver, unavailable(), "fail", "DENIAL_NOT_ENFORCED"),
        ):
            with self.subTest(probe=probe, code=code):
                spec, old, new = recordings()
                event(new, probe, 1)["result"] = first
                event(new, probe, 2)["result"] = second
                report = compare(spec, old, new)
                self.assertEqual(report["verdict"], gate)
                findings = report["cases"][0]["after"]["findings"]
                if code:
                    self.assertIn({"probe": probe, "code": code}, findings)
                else:
                    self.assertEqual(findings, [])

    def test_pair_keeps_the_supplied_row_order(self):
        # Sorting would put the buyer first and hide a first-row lookup bug.
        report = check_pair(
            lambda rows, key: rows[key],
            lambda rows, _key: next(iter(rows.values())),
            records={"neighbor": {"tier": "A"}, "buyer": {"tier": "A"}},
            target="buyer",
            neighbor="neighbor",
            field="tier",
            alternate="B",
            expected={"tier": "A"},
            changed={"tier": "B"},
        )
        self.assertEqual(report["verdict"], "fail")
        self.assertEqual(report["cases"][0]["output_delta"]["neighbor"], "changed")

    def test_export_rejects_raw_values_at_multiple_levels(self):
        spec, old, new = recordings()
        report = compare(spec, old, new)
        for text in documents(report).values():
            for marker in ("SyntheticArg42", "SyntheticRow42", "SyntheticSilver42"):
                self.assertNotIn(marker, text)
        report["raw_capture"] = new
        with self.assertRaises(InputError):
            documents(report)
        report = compare(spec, old, new)
        report["cases"][0]["after"]["worlds"][0]["data"] = payload("Silver")
        with self.assertRaises(InputError):
            documents(report)
