"""A single candidate must explain both the monetary split and every observed field."""

import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from rowprobekit import InputError, check_allocation_snapshots
from rowprobekit.cli import main


def snapshot(values, active=True, amount=10):
    facts = {s: {"units": v} for s, v in zip("ABC"[: len(values)], values, strict=True)}
    return {
        "active": active,
        "facts": facts,
        "expected": [{"source": s, "target": "Team", "amount": amount} for s in facts],
    }


def output(values, amount=10):
    parts = [
        {"source": s, "amount": amount, "facts": {"units": v} if v is not None else None}
        for s, v in zip("ABC"[: len(values)], values, strict=True)
    ]
    return {"target": "Team", "amount": amount * len(parts), "parts": parts}


def check(plans, *rows, unique=False):
    return check_allocation_snapshots(snapshots=plans, outputs=list(rows), require_unique=unique)


class SnapshotTests(unittest.TestCase):
    def test_pairwise_agreement_is_insufficient(self):
        # Each pair of observed fields coexists in a real candidate. No candidate has all three.
        plans = [snapshot([1, 1, 0]), snapshot([1, 0, 1]), snapshot([0, 1, 1])]
        report = check(plans, output([1, 1, 1]))
        self.assertEqual((report["verdict"], report["reason"]), ("fail", "NO_COMMON_SNAPSHOT"))
        self.assertEqual([c["conflict"] for c in report["candidates"]], [[0, 2], [0, 1], [0, 0]])
        for i in range(3):
            inputs = [1, 1, 1]
            inputs[i] = None
            review = check(plans, output(inputs))
            self.assertEqual((review["verdict"], review["eligible"]), ("review", [2 - i]))
            self.assertEqual(review["gaps"], [[0, i]])

    def test_every_observation_mask_and_active_set_against_explicit_completions(self):
        versions = [(1, 2, 1), (2, 1, 1), (2, 1, 1)]
        for active in product([True, False], repeat=3):
            plans = [snapshot(v, flag) for v, flag in zip(versions, active, strict=True)]
            for seen in product([1, 2, None], repeat=3):
                completions = set()
                for full in product([1, 2], repeat=seen.count(None)):
                    fill = iter(full)
                    completions.add(tuple(v if v is not None else next(fill) for v in seen))
                possible = [i for i, version in enumerate(versions) if version in completions]
                eligible = [i for i in possible if active[i]]
                for unique in (False, True):
                    report = check(plans, output(seen), unique=unique)
                    wanted = "pass"
                    if None in seen or (unique and len(possible) != 1):
                        wanted = "review"
                    self.assertEqual(report["verdict"], wanted if eligible else "fail", (seen, active))
                    self.assertEqual(report["compatible"], possible)
                    self.assertEqual(report["eligible"], eligible)

    def test_equal_contents_do_not_identify_a_revision(self):
        plans = [snapshot([2], active=False), snapshot([2])]
        row = output([2])
        self.assertEqual(check(plans, row)["verdict"], "pass")
        report = check(plans, row, unique=True)
        self.assertEqual(report["reason"], "AMBIGUOUS_EDITION")
        self.assertEqual((report["compatible"], report["eligible"]), ([0, 1], [1]))
        for i, plan in enumerate(plans):
            plan["facts"]["A"]["revision"] = i
        self.assertEqual(check(plans, row, unique=True)["reason"], "UNKNOWN_EVIDENCE")
        row["parts"][0]["facts"]["revision"] = 0
        self.assertEqual(check(plans, row)["reason"], "NO_ACTIVE_MATCH")
        row["parts"][0]["facts"]["revision"] = 1
        self.assertEqual(check(plans, row, unique=True)["verdict"], "pass")

    def test_joint_checks_block_mixing_approvals_even_when_each_check_can_pass(self):
        plans = [snapshot([1], amount=7), snapshot([2], amount=8)]
        wrong = check(plans, output([1], amount=8))
        self.assertEqual(wrong["reason"], "NO_COMMON_SNAPSHOT")
        first, second = wrong["candidates"]
        self.assertEqual((first["allocation"], first["cell"], first["conflict"]), ("fail", 0, None))
        self.assertEqual((second["allocation"], second["conflict"]), ("pass", [0, 0]))
        self.assertEqual(check(plans, output([None], amount=9))["reason"], "ALLOCATION_CONFLICT")
        self.assertEqual(check(plans, output([2], amount=8))["verdict"], "pass")

    def test_split_parts_must_each_match_the_same_source_state(self):
        plans = [snapshot([1]), snapshot([2])]
        a, b = output([1], 6), output([2], 4)
        report = check(plans, a, b)
        self.assertEqual(report["reason"], "NO_COMMON_SNAPSHOT")
        self.assertEqual([c["conflict"] for c in report["candidates"]], [[1, 0], [0, 0]])
        self.assertEqual(check(plans, output([1], 4), a)["verdict"], "pass")

    def test_source_set_can_change_and_foreign_contributions_are_never_repaired(self):
        plans = [snapshot([1]), snapshot([1, 2])]
        self.assertEqual(check(plans, output([1, 2]))["eligible"], [1])
        self.assertEqual(check(plans, output([1]))["eligible"], [0])
        row = output([1])
        row["parts"][0]["source"] = "Other"
        self.assertEqual(check(plans, row)["verdict"], "fail")
        row["parts"][0].update(source=None, facts=None)
        report = check(plans, row)
        self.assertEqual((report["verdict"], report["eligible"]), ("review", [0]))
        row["parts"] = None
        self.assertEqual(check(plans, row)["gaps"], [[0, None]])
        row["parts"] = []
        self.assertEqual(check(plans, row)["verdict"], "fail")

    def test_preserve_known_contradictions_when_other_fields_are_missing(self):
        plan = snapshot([1])
        plan["facts"]["A"]["detail"] = "private"
        self.assertEqual(check([plan], output([1]))["verdict"], "review")
        report = check([plan], output([True]))
        self.assertEqual(report["gaps"], [[0, 0]])
        self.assertEqual(report["verdict"], "fail")
        self.assertEqual(check([plan], output(["1"]))["verdict"], "fail")

    def test_redaction_and_no_mutation(self):
        plan, row = snapshot(["PrivateValue"], amount=9999), output(["PrivateValue"], amount=9999)
        plan["facts"]["PrivateSource"] = plan["facts"].pop("A")
        plan["expected"][0]["source"] = row["parts"][0]["source"] = "PrivateSource"
        saved = deepcopy((plan, row))
        report = check([plan], row)
        self.assertEqual(saved, (plan, row))
        self.assertEqual(report["verdict"], "pass")
        for private in ("PrivateValue", "PrivateSource", "units", "9999", "Team"):
            self.assertNotIn(private, json.dumps(report))

    def test_reject_incomplete_or_non_json_policies_even_if_an_earlier_candidate_passes(self):
        plan, row = snapshot([1]), output([1])
        for facts in (None, {}, {"A": {}}, {"B": {"units": 1}}, {"A": {"changed": 1}}):
            with self.assertRaises(InputError):
                check([plan, {**plan, "facts": facts}], row)
        for bogus in (None, [], [plan] * 17, [{**plan, "active": 1}], [{**plan, "extra": 0}]):
            with self.assertRaises(InputError):
                check(bogus, row)
        for value in ([1], {}, 0.5, None, 2**53, "\ud800"):
            with self.assertRaises(InputError):
                check([snapshot([value])], row)
        for fields in ({"unknown": 1}, {}, False, {"units": 1.0}, {"x": None}):
            item = deepcopy(row)
            item["parts"][0]["facts"] = fields
            with self.assertRaises(InputError):
                check([plan], item)
        for source, fields in ((None, {"units": 1}), ("", None), ("A", {"k": [4]})):
            item = deepcopy(row)
            item["parts"][0].update(source=source, facts=fields)
            with self.assertRaises(InputError):
                check([plan], item)
        with self.assertRaises(InputError):
            check([plan], row, unique=1)
        with self.assertRaises(InputError):
            check([plan], {**row, "parts": [{**row["parts"][0], "extra": 0}]})


class SnapshotCLITests(unittest.TestCase):
    def test_private_documents_are_separate_and_keep_cli_exit_semantics(self):
        with TemporaryDirectory() as temp:
            policy, writer = (Path(temp) / name for name in ("policy.json", "writer.json"))
            plans = [snapshot(["SecretOne"]), snapshot(["SecretOne"])]
            doc = {"format": "rowprobekit/snapshot-policy-v1", "snapshots": plans}
            policy.write_text(json.dumps(doc), encoding="utf-8")

            def run(code, *args):
                stdout, stderr = StringIO(), StringIO()
                with redirect_stdout(stdout), redirect_stderr(stderr):
                    status = main(["snapshots", str(policy), str(writer), *args])
                self.assertEqual(status, code)
                self.assertNotIn("Secret", stdout.getvalue() + stderr.getvalue())
                self.assertEqual(bool(stderr.getvalue()), status == 2)
                return stdout.getvalue()

            for value, status in (("SecretOne", 0), ("SecretTwo", 1), (None, 3)):
                row = output([value])
                payload = {"format": "rowprobekit/snapshot-output-v1", "outputs": [row]}
                writer.write_text(json.dumps(payload), encoding="utf-8")
                self.assertEqual(json.loads(run(status, "--json")), check(plans, row))
                explanation = run(status)
                if status == 0:
                    self.assertIn("AMBIGUOUS_EDITION", run(3, "--require-unique"))
                if status == 1:
                    self.assertIn("[0, 0]", explanation)
            for malformed in ('{"Secret":1,"Secret":2}', json.dumps(doc), "{", "[]"):
                writer.write_text(malformed, encoding="utf-8")
                self.assertEqual(run(2), "")


if __name__ == "__main__":
    unittest.main()
