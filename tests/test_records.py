"""Regression and fixture provenance controls. All keys below are synthetic."""

from copy import deepcopy
from unittest import TestCase

from rowprobekit import InputError, bind_fixture, capture, check_pair, check_records, compare, denied
from rowprobekit.output import documents

SPEC = {
    "format": "rowprobekit/v1",
    "name": "dispatch",
    "cases": [
        {
            "id": "route",
            "tool": "lookup",
            "args": {},
            "expect": {"grade": 1},
            "probes": [
                {"id": "other", "kind": "invariant"},
                {"id": "own", "kind": "responsive", "expect": {"grade": 2}},
            ],
        }
    ],
}
RECORDS = {"SAMPLE_C": {"grade": 1}, "SAMPLE_B": {"grade": 1}, "SAMPLE_A": {"grade": 1}}
OPTIONS = {
    "records": RECORDS,
    "target": "SAMPLE_A",
    "field": "grade",
    "alternate": 2,
    "expected": {"grade": 1},
    "changed": {"grade": 2},
}


def direct(data, key):
    return data[key]


def last(data, _key):
    return data[next(reversed(data))]


def pair(**updates):
    return check_pair(direct, last, **{**OPTIONS, "neighbor": "SAMPLE_B", **updates})


class RecordTests(TestCase):
    def test_fixture_changes_break_comparability(self):
        original = deepcopy(SPEC)
        alt = dict(reversed(RECORDS.items()))
        first = bind_fixture(original, RECORDS)
        second = bind_fixture(original, alt)
        self.assertNotEqual(first, second)
        self.assertEqual(bind_fixture(first, RECORDS), first)
        self.assertNotIn("fixture_sha256", original)
        self.assertIsNot(first["cases"], original["cases"])
        with self.assertRaises(InputError):
            bind_fixture(first, alt)
        old = capture(first, "left", lambda *_: denied())
        other = capture(second, "right", lambda *_: denied())
        with self.assertRaisesRegex(InputError, "mismatch"):
            compare(first, old, other)
        # An idempotent bind produces matching fingerprints on separate runs.
        self.assertEqual(first, bind_fixture(SPEC, deepcopy(RECORDS)))

    def test_no_implicit_rotations_for_ordered_operations(self):
        fixed = check_records(direct, last, **OPTIONS, rotate=False)
        self.assertEqual(fixed["verdict"], "pass")
        self.assertEqual(fixed["summary"]["cases"], 1)
        self.assertEqual(fixed["summary"]["candidate_calls"], 8)
        rotated = check_records(direct, last, **OPTIONS)
        self.assertEqual(rotated["verdict"], "fail")
        self.assertEqual(rotated["summary"]["candidate_calls"], 24)
        self.assertEqual([c["gate"] for c in rotated["cases"]], ["pass", "fail", "fail"])
        self.assertEqual(
            [x["probe"] for x in rotated["cases"][2]["after"]["findings"]], ["other-02", "target"]
        )
        self.assertNotEqual(fixed["contract_sha256"], rotated["contract_sha256"])
        self.assertEqual(check_records(direct, direct, **OPTIONS)["verdict"], "pass")
        for doc in documents(rotated).values():
            for k in RECORDS:
                self.assertNotIn(k, doc)

    def test_every_edit_starts_from_a_fresh_ordered_seed(self):
        before = deepcopy(RECORDS)
        seen = []

        def collect(data, key):
            seen.append((tuple(data), tuple(k for k, v in data.items() if v["grade"] == 2)))
            result = data[key]
            data.clear()
            return result

        report = check_records(direct, collect, **OPTIONS)
        self.assertEqual(report["verdict"], "pass")
        self.assertEqual(seen[:12], seen[12:])
        self.assertEqual({r[-1] for r, _ in seen}, set(RECORDS))
        for shift in range(3):
            n = 4 * shift
            expected_order = tuple(RECORDS)[shift:] + tuple(RECORDS)[:shift]
            self.assertEqual([order for order, _ in seen[n : n + 4]], [expected_order] * 4)
            self.assertEqual(
                [edited for _, edited in seen[n : n + 4]], [(), ("SAMPLE_C",), ("SAMPLE_B",), ("SAMPLE_A",)]
            )
        self.assertEqual(before, RECORDS)

    def test_binding_includes_other_values_and_row_order(self):
        one = pair()
        altered = pair(records={**RECORDS, "SAMPLE_C": {"grade": 3}})
        reordered = pair(records=dict(reversed(RECORDS.items())))
        self.assertEqual(len({c["contract_sha256"] for c in (one, altered, reordered)}), 3)

    def test_pair_deliberately_requires_an_initial_tie(self):
        other = {**RECORDS, "SAMPLE_B": {"grade": 3}}
        with self.assertRaises(InputError):
            pair(records=other)
        report = check_records(direct, direct, **{**OPTIONS, "records": other})
        self.assertEqual(report["verdict"], "pass")
        for update in (
            {"neighbor": "SAMPLE_A"},
            {"target": "absent"},
            {"field": "missing"},
            {"alternate": 1},
            {"neighbor": "missing"},
            {"neighbor": None},
            {"name": "bad name"},
            {"changed": {"grade": 1}},
        ):
            with self.subTest(update=update), self.assertRaises(InputError):
                pair(**update)

    def test_invalid_size_or_no_op(self):
        for update in (
            {"records": {f"r{n}": {"grade": 1} for n in range(32)}},
            {"records": {"SAMPLE_A": {"grade": 1}}},
            {"rotate": 1},
            {"records": {**RECORDS, "SAMPLE_C": {"grade": 2}}},
        ):
            with self.subTest(update=update), self.assertRaises(InputError):
                check_records(direct, direct, **{**OPTIONS, **update})

    def test_pair_does_not_use_the_reference_as_truth(self):
        def incorrect(rows, _):
            return rows["SAMPLE_B"]

        report = check_pair(incorrect, incorrect, **OPTIONS, neighbor="SAMPLE_B")
        self.assertEqual(report["cases"][0]["transition"], "persistent")
        self.assertEqual(report["verdict"], "fail")
        self.assertEqual(set(report["cases"][0]["output_delta"].values()), {"same"})

    def test_no_cross_call_aliasing(self):
        values = {"A": {"grade": [1]}, "B": {"grade": [1]}}
        alt = [2]
        expected = {"grade": [1]}
        changed = {"grade": [2]}

        def mutate(data, target):
            alt[0] = 100
            values.clear()
            expected.clear()
            changed.clear()
            return data[target]

        doc = check_pair(
            mutate,
            direct,
            records=values,
            target="A",
            neighbor="B",
            field="grade",
            alternate=alt,
            expected=expected,
            changed=changed,
        )
        self.assertEqual(doc["verdict"], "pass")
