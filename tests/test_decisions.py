"""Table-driven decision oracle, kept separate from engine status and code rules."""

from copy import deepcopy
from itertools import product
from unittest import TestCase

from rowprobekit import InputError, capture, check_records, compare, denied, ok, unavailable
from rowprobekit.wire import validate_report


def manifest(traced):
    return {
        "format": "rowprobekit/v1",
        "name": "test",
        "cases": [
            {
                "id": "A",
                "tool": "status",
                "args": {},
                "expect": {"stock": 5},
                **({"sources": ["approved"]} if traced else {}),
                "probes": [
                    {"id": "other", "kind": "invariant"},
                    {"id": "target", "kind": "responsive", "expect": {"stock": 7}},
                    {"id": "removed", "kind": "deny"},
                ],
            }
        ],
    }


def correct(_case, probe, *_):
    if probe == "removed":
        return denied()
    return ok({"stock": 7 if probe == "target" else 5}, ["approved"])


def alternatives(probe):
    value = {"stock": 7 if probe == "target" else 5}
    return {
        "correct-data": ok(value, ["approved"]),
        "no-trace": ok(value),
        "excess-row": ok(value, ["side", "approved"]),
        "wrong-value": ok({"stock": -1}, ["approved"]),
        "extra": ok({**value, "email": "synthetic"}, ["approved"]),
        "absent-field": ok({}, ["approved"]),
        "refused": denied(),
        "error": unavailable(),
        "absent": None,
    }


def expected(labels, trace, refusal):
    # This deliberately uses the known test construction, never evaluator codes.
    good = {"refused"} if refusal else {"correct-data"}
    incomplete = {"error", "absent"}
    if not refusal:
        if trace:
            incomplete.add("no-trace")
        else:
            good.update(("no-trace", "excess-row"))
    if not labels <= good | incomplete:
        return "fail"
    return "review" if labels & incomplete else "pass"


class Decisions(TestCase):
    def test_two_attempts_against_reference_table(self):
        visited = 0
        for trace in (True, False):
            spec = manifest(trace)
            old = capture(spec, "old", correct)
            for probe in ("base", "other", "target", "removed"):
                outcomes = alternatives(probe)
                for pair in product(outcomes, repeat=2):
                    new = deepcopy(old)
                    new["build"] = "next"
                    for e in new["events"]:
                        if e["probe"] == probe:
                            e["result"] = outcomes[pair[e["attempt"] - 1]]
                    new["events"] = [e for e in new["events"] if e["result"] is not None]
                    report = compare(spec, old, new)
                    validate_report(report)
                    self.assertEqual(
                        report["verdict"],
                        expected(set(pair), trace, probe == "removed"),
                        (trace, probe, pair),
                    )
                    visited += 1
        self.assertEqual(visited, 648)

    def test_unstable_refusal_is_a_known_mismatch(self):
        spec = manifest(True)
        old = capture(spec, "old", correct)
        new = capture(spec, "next", correct)
        new["events"][0]["result"] = denied()
        doc = compare(spec, old, new)
        base = doc["cases"][0]["after"]["worlds"][0]
        self.assertEqual((base["value"], base["status"], base["verdict"]), ("mismatch", "unknown", "fail"))
        self.assertEqual(doc["summary"]["evidence"]["after"]["eligible"]["mismatch"], 1)

    def test_mixed_values_can_have_separate_edits(self):
        args = {
            "records": {"yes": {"ready": True}, "no": {"ready": False}},
            "target": "yes",
            "field": "ready",
            "expected": {"ready": True},
            "changed": {"ready": False},
        }
        alternatives = {"yes": False, "no": True}

        def lookup(rows, key):
            return rows[key]

        result = check_records(lookup, lookup, alternates=alternatives, **args)
        self.assertEqual(result["verdict"], "pass")
        for invalid in (
            {},
            {"alternates": {"yes": False}},
            {"alternates": alternatives, "alternate": None},
            {"alternates": {**alternatives, "x": True}},
            {"alternates": {"yes": False, "no": False}},
        ):
            with self.assertRaises(InputError):
                check_records(lookup, lookup, **args, **invalid)

    def test_sanitized_callback_location(self):
        def good(rows, key):
            return rows[key]

        def broken(rows, key):
            if rows["B"]["state"] == "new":
                raise RuntimeError("CUSTOMER_VALUE")
            return rows[key]

        with self.assertRaises(InputError) as e:
            check_records(
                good,
                broken,
                records={"A": {"state": "old"}, "B": {"state": "old"}},
                target="A",
                field="state",
                alternate="new",
                expected={"state": "old"},
                changed={"state": "new"},
            )
        self.assertIn("candidate / order-01 / other-02 / attempt 1", str(e.exception))
        self.assertNotIn("CUSTOMER_VALUE", str(e.exception))
