"""Independent finite checks of the fixture diagnostic and its boundary."""

from __future__ import annotations

import io
import itertools
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from rowprobekit import InputError, audit_keys, load
from rowprobekit.cli import main
from rowprobekit.key_audit import key_document

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/pickup.keys.json"


def subsets(items):
    return [frozenset(part) for n in range(1, len(items) + 1) for part in itertools.combinations(items, n)]


class KeyAuditTest(unittest.TestCase):
    def setUp(self):
        self.sample = load(EXAMPLE)

    def test_document_restores_omissions_and_allows_an_override(self):
        legacy = key_document(self.sample)
        self.assertNotIn("focus", legacy)
        keep_all = {**self.sample, "omit": []}
        self.assertEqual(key_document(keep_all), legacy)
        saved = {**self.sample, "omit": ["account", "site"]}
        original = deepcopy(saved)
        focus = key_document(saved)
        self.assertEqual(focus["focus"]["omit"], ["site", "account"])
        self.assertEqual(focus, key_document(self.sample, omit=["site", "account"]))
        override = key_document(self.sample, omit=["ticket"])
        for plan in (keep_all, saved):
            self.assertEqual(key_document(plan, omit=["ticket"]), override)
            with self.assertRaises(InputError):
                key_document(plan, omit=[])
        self.assertEqual(saved, original)
        with self.assertRaises(InputError):
            audit_keys(
                self.sample["records"], target=self.sample["target"], match=self.sample["match"], omit=[]
            )

    def test_overriding_an_invalid_saved_omission_still_fails(self):
        for bad in (None, False, 0, "", "site", {}, [None], [[]], ["site", "site"], ["ready"], ["bad!"]):
            for override in (None, ["ticket"]):
                with self.subTest(saved=bad, override=override), self.assertRaises(InputError):
                    key_document({**self.sample, "omit": bad}, omit=override)

    def test_pickup_and_witness_positions(self):
        sample = self.sample
        original = deepcopy(sample)
        first = key_document(sample, omit=["ticket"])
        self.assertEqual(sample, original)
        self.assertEqual(first["counts"], {"witness": 3, "gap": 3, "unique": 1})
        self.assertEqual(first["focus"]["status"], "gap")
        self.assertEqual(first["unique_when_dropped"], ["account"])
        self.assertEqual([g["omit"] for g in first["minimum"]], [["site"], ["ticket"]])
        rows = sample["records"]
        twin = {**rows["original"], "ticket": "Q4"}
        sample["records"] = {"new": twin, **rows}
        before = key_document(sample, omit=["ticket"])
        self.assertEqual(before["counts"], {"witness": 5, "gap": 1, "unique": 1})
        self.assertEqual(before["focus"]["before"], 1)
        self.assertEqual(before["focus"]["same_projection"], 1)
        twin["ready"] = True
        sample["records"] = {**rows, "new": twin}
        after = key_document(sample, omit=["ticket"])
        self.assertEqual(after["focus"]["before"], 0)
        self.assertEqual(after["focus"]["after"], 1)
        self.assertEqual(after["focus"]["same_projection"], 0)
        # A third site is a separate, synthetic assumption.
        sample["records"]["third"] = {**rows["original"], "site": "third"}
        complete = key_document(sample, omit=["account"])
        self.assertEqual(complete["counts"], {"witness": 6, "gap": 0, "unique": 1})
        self.assertEqual(complete["focus"]["status"], "unique")
        self.assertEqual(complete["verdict"], "pass")

    def test_compare_to_naive_query_enumeration(self):
        # Every subset of the seven non-target rows over three binary fields,
        # and all nonempty omissions. This oracle does direct equality matching.
        fields = ["one", "two", "three"]
        options = subsets(fields)
        all_records = [
            dict(zip(fields, triplet, strict=True)) for triplet in itertools.product([0, 1], repeat=3)
        ]
        total = 0
        for size in range(8):
            for choices in itertools.combinations(all_records[1:], size):
                base = all_records[0]
                rows = {f"j{i}": row for i, row in enumerate(choices)}
                rows["t"] = base
                for drop in options:
                    actual = audit_keys(rows, target="t", match=fields, omit=sorted(drop))
                    found = [
                        row for row in choices if all(row[f] == base[f] for f in fields if f not in drop)
                    ]
                    self.assertEqual(actual["focus"]["before"], len(found))
                    self.assertEqual(actual["focus"]["status"], "witness" if found else "gap")
                    total += 1
        self.assertEqual(total, 896)

    def test_minimal_feasible_sets_against_all_unique_families(self):
        fields = ["site", "account", "ticket"]
        options = subsets(fields)
        # Ground truth by actually adding a second binary row and checking
        # uniqueness after projection, without relying on the subset recurrence.
        base = dict.fromkeys(fields, 0)
        n = 0
        for family in subsets(options):
            data = audit_keys({"row": base}, target="row", match=fields, unique=[sorted(k) for k in family])
            possible = set()
            for changed in options:
                alt = {f: int(f in changed) for f in fields}
                if all([base[f] for f in k] != [alt[f] for f in k] for k in family):
                    possible.add(changed)
            minimum = {v for v in possible if not any(u < v for u in possible)}
            self.assertEqual({frozenset(g["omit"]) for g in data["minimum"]}, minimum)
            self.assertEqual(data["counts"]["gap"], len(possible))
            self.assertEqual(data["counts"]["unique"], 7 - len(possible))
            n += 1
        self.assertEqual(n, 127)

    def test_composite_minimum_and_third_party_rows(self):
        policy = {"target": "A", "match": ["a", "b", "c"], "unique": [["a", "c"], ["b", "c"]]}
        base = {"A": {"a": 1, "b": 1, "c": "one"}}
        result = audit_keys(base, **policy)
        self.assertEqual([p["omit"] for p in result["minimum"]], [["a", "b"], ["c"]])
        test = {**base, "B": {"a": 2, "b": 2, "c": "one"}, "C": {"a": 1, "b": 1, "c": "two"}}
        self.assertEqual(audit_keys(test, **policy)["verdict"], "pass")
        with self.assertRaises(InputError):
            audit_keys({**test, "D": {"a": 2, "b": 9, "c": "one"}}, **policy)

    def test_strict_equality_and_output_minimization(self):
        rows = {
            "t": {"typed": False, "p": {"maybe": False}},
            "secretalias": {"typed": 0, "p": {"maybe": 0}},
            "another": {"typed": "PRIVATE-SENTINEL", "p": {"maybe": False}},
        }
        out = audit_keys(rows, target="t", match=["typed"], project=["p"], omit=["typed"])
        self.assertEqual(out["focus"]["same_projection"], 1)
        self.assertEqual(out["focus"]["after"], 2)
        self.assertNotIn("secretalias", json.dumps(out))
        self.assertNotIn("PRIVATE-SENTINEL", json.dumps(out))
        one = audit_keys({"only": {"x": 1}}, target="only", match=["x"])
        self.assertNotIn("same_projection", one["minimum"][0])
        self.assertEqual(one["verdict"], "review")

    def test_errors_and_resource_limits(self):
        for change in (
            {"format": "unknown"},
            {"added": "unexpected"},
            {"project": None},
            {"project": []},
            {"project": ["missing"]},
            {"match": []},
            {"match": ["ticket", "ticket"]},
            {"match": ["a" + str(i) for i in range(11)]},
            {"unique": [["ticket", "site"], ["site", "ticket"]]},
            {"unique": [["notPresent"]]},
            {"unique": [["account"]] * 17},
            {"unique": [[]]},
            {"unique": [["ticket"]]},
            {"unique": []},
            {"target": "missing"},
            {"records": {f"t{i}": {"a": i} for i in range(4097)}, "target": "t0"},
        ):
            with self.subTest(fields=list(change)), self.assertRaises(InputError):
                key_document({**self.sample, **change})
        for bad in [None, 0.5, [], {}, [1], object()]:
            with self.assertRaises(InputError):
                audit_keys({"row": {"x": bad}}, target="row", match=["x"])
        for bad in [["unknown"], [], ["site", "site"]]:
            with self.assertRaises(InputError):
                key_document(self.sample, omit=bad)

    def test_cli_does_not_print_source_rows(self):
        def call(*args):
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = main(["keys", *args])
            self.assertNotIn("acct-b", out.getvalue() + err.getvalue())
            return code, out.getvalue()

        code, value = call(str(EXAMPLE), "--omit", "site", "account", "--json")
        self.assertEqual(code, 3)
        self.assertEqual(json.loads(value)["focus"]["after"], 1)
        self.assertEqual(call(str(EXAMPLE), "--omit", "unknown")[0], 2)
        self.assertIn("gap", call(str(EXAMPLE))[1])
        with TemporaryDirectory() as path:
            file = Path(path) / "plan.json"
            file.write_text(json.dumps({**self.sample, "omit": ["ticket"]}))
            self.assertEqual(json.loads(call(str(file), "--json")[1])["focus"]["omit"], ["ticket"])
            override = call(str(file), "--omit", "account", "--json")
            self.assertEqual(json.loads(override[1])["focus"]["omit"], ["account"])
            file.write_text(json.dumps({**self.sample, "omit": []}))
            self.assertNotIn("focus", json.loads(call(str(file), "--json")[1]))
            file.write_text(json.dumps({**self.sample, "omit": ["unknown"]}))
            self.assertEqual(call(str(file), "--omit", "site")[0], 2)
            file.write_text(json.dumps({**self.sample, "match": ["account"], "unique": [["account"]]}))
            # A single predicate dropped entirely matches every other account.
            self.assertEqual(call(str(file))[0], 0)
            file.write_text(
                json.dumps(
                    {
                        "format": self.sample["format"],
                        "target": "t",
                        "records": {"t": {"x": 0}, "other": {"x": 1}},
                        "match": ["x"],
                    }
                )
            )
            self.assertEqual(call(str(file))[0], 0)


if __name__ == "__main__":
    unittest.main()
