"""Check contradictions that survive re-counting the findings and evidence."""

from copy import deepcopy
from itertools import product
from unittest import TestCase

from rowprobekit import InputError, capture, compare, denied, ok, unavailable
from rowprobekit.engine import evidence_counts
from rowprobekit.wire import validate_report


def report(*, before=None, after=None, observed=False):
    case = {
        "id": "one",
        "tool": "lookup",
        "args": {},
        "expect": {"n": 1},
        "sources": ["one"],
        "probes": [
            {"id": "other", "kind": "invariant"},
            {"id": "own", "kind": "responsive", "expect": {"n": 2}},
            {"id": "gone", "kind": "deny", **({"expect_no_rows": True} if observed else {})},
        ],
    }
    spec = {"format": "rowprobekit/v1", "name": "test", "cases": [case]}

    def correct(_case, probe, *_):
        if probe == "gone":
            return denied([]) if observed else denied()
        return ok({"n": 2 if probe == "own" else 1}, ["one"])

    def run(build, replacements):
        data = capture(spec, build, correct)
        for event in data["events"]:
            if replacements and event["probe"] in replacements:
                event["result"] = replacements[event["probe"]][event["attempt"] - 1]
        data["events"] = [event for event in data["events"] if event["result"] is not None]
        return data

    return compare(spec, run("left", before), run("right", after))


def alter(original, probe, **changes):
    """Keep the derived lists and counters consistent with the edited condition."""
    data = deepcopy(original)
    side = data["cases"][0]["after"]
    next(w for w in side["worlds"] if w["id"] == probe).update(changes)
    side["findings"] = [{"probe": w["id"], "code": c} for w in side["worlds"] for c in w["codes"]]
    data["summary"]["evidence"]["after"] = evidence_counts(data["cases"], "after")
    return data


def reader_examples():
    """Synthetic v1/v2 matrix for the optional Node reader check."""
    values = ({"n": 1}, {"n": 2}, {"n": 9}, {}, {"z": 3}, {"n": 1, "z": 1})
    traces = (None, [], ["one"], ["two"])
    outcomes = [None, unavailable(), denied()] + [ok(data, rows) for data, rows in product(values, traces)]
    for observed, probe in product((False, True), ("base", "other", "own", "gone")):
        choices = outcomes
        if observed and probe == "gone":
            choices = [*outcomes, denied([]), denied(["two"])]
        for pair in product(choices, repeat=2):
            yield report(observed=observed, after={probe: pair})

    def stable(base, probe):
        return {"base": (base, base), "other": (probe, probe), "own": (probe, probe)}

    # Include wrong bases on either side, with and without a change of output.
    for a, b, c, d in product([ok({"n": n}, ["one"]) for n in range(4)], repeat=4):
        yield report(before=stable(a, b), after=stable(c, d))


def contradictions():
    good, wrong = ok({"n": 1}, ["one"]), ok({"n": 9}, ["one"])
    missing = report(after={"base": (None, None)})
    yield "no call timed out", alter(missing, "base", codes=["MISSING_CALL", "UNAVAILABLE"])
    yield "no visible rows", alter(missing, "base", codes=["MISSING_CALL", "SOURCE_MISSING"])
    yield "unknown with matching rows", alter(missing, "base", source="match")
    yield "missing and unstable", alter(missing, "base", codes=["MISSING_CALL", "UNSTABLE"])
    timeout = report(after={"base": (good, unavailable())})
    yield "timeout and unstable", alter(timeout, "base", codes=["UNAVAILABLE", "UNSTABLE"])
    yield "unstable without a violation", alter(timeout, "base", codes=["UNSTABLE"])
    single = report(after={"base": (wrong, None)})
    yield (
        "denied and returned",
        alter(single, "base", codes=["MISSING_CALL", "UNEXPECTED_DENIAL", "VALUE_MISMATCH"]),
    )
    yield "premature field diagnosis", alter(single, "base", codes=["MISSING_CALL", "MISSING_FIELDS"])
    yield (
        "confirmed value without response",
        alter(single, "base", codes=["MISSING_CALL", "UNAVAILABLE", "VALUE_MISMATCH"]),
    )
    refusal = report(after={"gone": (denied(["one"]), None)}, observed=True)
    yield (
        "one row trace both missing and different",
        alter(refusal, "gone", codes=["MISSING_CALL", "SOURCE_MISSING", "SOURCE_MISMATCH"]),
    )
    yield (
        "unobserved refusal rows",
        alter(refusal, "gone", codes=["MISSING_CALL", "UNAVAILABLE", "SOURCE_MISMATCH"]),
    )
    denied_pair = report(after={"base": (denied(), denied())})
    yield "denial with fields", alter(denied_pair, "base", codes=["UNEXPECTED_DENIAL", "EXTRA_FIELDS"])
    leaked = report(after={"gone": (good, good)})
    yield "denial evaluated as ordinary value", alter(leaked, "gone", codes=["VALUE_MISMATCH"])
    wrong_base = report(after={"base": (wrong, wrong)})
    yield "ordinary value evaluated as denial", alter(wrong_base, "base", codes=["DENIAL_NOT_ENFORCED"])
    yield "duplicate diagnosis", alter(wrong_base, "base", codes=["EXTRA_FIELDS", "VALUE_MISMATCH"])
    yield "both correct but different", alter(report(), "other", relation="changed")
    yield "both correct but stuck", alter(report(), "own", relation="same")
    changed = report(after={"other": (wrong, wrong), "own": (good, good)})
    yield "changed invariant without specific finding", alter(changed, "other", codes=["VALUE_MISMATCH"])
    yield "stuck response without specific finding", alter(changed, "own", codes=["VALUE_MISMATCH"])
    pair = {"base": (wrong, wrong), "other": (wrong, wrong)}
    same = report(before=pair, after=pair)
    yield "same value with different fields", alter(same, "base", codes=["MISSING_FIELDS"])
    same["cases"][0]["output_delta"]["other"] = "changed"
    yield "only one of four equal outputs changed", same


class ReportConsistency(TestCase):
    def test_inconsistent_observations(self):
        for name, data in contradictions():
            with self.subTest(name=name), self.assertRaises(InputError):
                validate_report(data)

    def test_wrong_anchor_and_incomplete_evidence_can_coexist(self):
        # A correct probe may differ from a wrong base, or match it for a responsive edit.
        wrong_base = ok({"n": 2}, ["one"])
        data = report(
            before={"base": (wrong_base, wrong_base)},
            after={
                "base": (ok({"n": 1}), ok({"n": 1}, ["other"])),
                "other": (denied(), ok({"extra": 1})),
                "own": (ok({"n": 2}, ["other"]), unavailable()),
                "gone": (denied(), denied(["one"])),
            },
            observed=True,
        )
        validate_report(data)
        self.assertEqual(data["verdict"], "fail")
        self.assertEqual(data["cases"][0]["transition"], "unresolved")
