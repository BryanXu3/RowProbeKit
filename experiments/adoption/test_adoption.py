"""The initial exercise remains frozen; additional checks use fresh copies."""

from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.adoption import normalized, replay
from rowprobekit import InputError, fingerprint, review_recordings, validate_review
from rowprobekit.cli import main


class AdoptionTest(unittest.TestCase):
    def setUp(self):
        plan, observe, _ = replay._components()
        self.plan = plan()
        self.approved = observe(self.plan, "accepted")
        self.candidate = observe(self.plan, "r16")

    def evaluate(self, **kwargs):
        return review_recordings(self.plan, self.approved, self.candidate, **kwargs)

    def test_frozen_comparison_matches_original(self):
        self.assertEqual(len(json.loads(replay.FROZEN.read_bytes())), 7)
        stored = json.loads(replay.RESULT.read_bytes())
        self.assertEqual(replay.run(), stored)
        self.assertEqual(stored["eligible"], 15)
        self.assertEqual(stored["outside"], 1)
        self.assertEqual(stored["categories"], {"pass": 2, "review": 4, "fail": 9})
        self.assertEqual(stored["summary"]["kit"]["lines"], 111)
        self.assertEqual(stored["summary"]["plain"]["lines"], 46)

    def test_replay_and_normalization(self):
        loaded = json.loads(replay.RESULT.read_bytes())
        plan, observe, _ = replay._components()
        for build, entry in loaded["builds"].items():
            with self.subTest(build=build):
                self.candidate = observe(self.plan, build)
                review = self.evaluate()
                validate_review(review)
                self.assertEqual(review["tools"][0]["coverage"]["linked"], 6)
                self.assertEqual(normalized.score(plan(), self.approved, self.candidate), entry["expected"])

    def test_no_mutation_or_replication_of_private_content(self):
        original = deepcopy((self.plan, self.approved, self.candidate))
        value = self.evaluate()
        self.assertEqual((self.plan, self.approved, self.candidate), original)
        for token in ("acct-", "rec-a", "Q3", "ticket", "assigned library pickup"):
            self.assertNotIn(token, str(value))
        self.assertEqual(value["approval_sha256"], fingerprint(value["approval"]))
        value["candidate"]["tools"][0]["grants"][0]["role"] = "X"
        self.assertEqual((self.plan, self.approved, self.candidate), original)

    def test_capture_normalization_and_lock(self):
        result = self.evaluate()
        token = result["approval_sha256"]
        for data in self.approved, self.candidate:
            data["calls"].reverse()
            data["rights"].reverse()
        self.assertEqual(self.evaluate(expected_lock=token), result)
        self.approved["definition"]["description"] = "alternate"
        with self.assertRaises(InputError):
            self.evaluate(expected_lock=token)

    def test_bound_order_of_fixture_rows(self):
        token = self.evaluate()["approval_sha256"]
        self.plan["cases"][0]["worlds"][0]["fixture"]["rows"].reverse()
        with self.assertRaises(InputError):
            self.evaluate(expected_lock=token)

    def test_empty_missing_positive_and_impossible_observations(self):
        self.candidate["calls"].clear()
        self.assertEqual(self.evaluate()["verdict"], "review")
        self.candidate["calls"].append({**self.approved["calls"][0], "reply": {"ready": 0}})
        self.assertEqual(self.evaluate()["verdict"], "fail")
        event = self.candidate["calls"][0]
        for changes in [
            {"result": "refuse"},
            {"result": "unknown"},
            {"result": "unknown", "reply": None},
            {"result": "error"},
            {"round": True},
            {"picked": ["first", "first"]},
            {"reply": None},
            {"case": {}},
            {"world": []},
            {"extra": None},
        ]:
            self.candidate["calls"] = [{**event, **changes}]
            with self.subTest(change=changes), self.assertRaises(InputError):
                self.evaluate()
        self.candidate["calls"] = [event, deepcopy(event)]
        with self.assertRaises(InputError):
            self.evaluate()

    def test_invalid_plans_are_never_accepted(self):
        fresh = deepcopy(self.plan)
        for index, changes in [
            (0, {"name": "original"}),
            (0, {"rule": "maybe"}),
            (1, {"expected": {"ready": 0}}),
            (2, {"name": "base", "rule": "base"}),
            (3, {"expected": {"ready": False}}),
            (4, {"expected": {"ready": True}}),
            (4, {"extra": 2}),
        ]:
            self.plan = deepcopy(fresh)
            self.plan["cases"][0]["worlds"][index].update(changes)
            with self.subTest(change=changes), self.assertRaises(InputError):
                self.evaluate()

    def test_approved_must_match_and_cover(self):
        original = deepcopy(self.approved)
        self.approved["calls"].pop()
        with self.assertRaises(InputError):
            self.evaluate()
        self.approved = deepcopy(original)
        self.approved["rights"].pop()
        with self.assertRaises(InputError):
            self.evaluate()
        self.approved = deepcopy(original)
        addition = {**self.approved["rights"][0], "role": "unmapped"}
        for run in (self.approved, self.candidate):
            run["rights"].append(addition)
        self.assertEqual(self.evaluate()["verdict"], "review")

    def test_cli_recompute_with_originals_and_protected_digest(self):
        def run(*args):
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                rc = main(["replay", *paths, "--json", *args])
            return rc, out.getvalue()

        with TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "review"
            paths = []
            for i, obj in enumerate((self.plan, self.approved, self.candidate)):
                path = root / f"data-{i}.json"
                paths.append(str(path))
                path.write_text(json.dumps(obj))
            status, printed = run("--out", str(output))
            self.assertEqual(status, 0)
            report = json.loads(printed)
            self.assertEqual(report, self.evaluate())
            lock = report["approval_sha256"]
            stored = output / "review.json"
            self.assertEqual(run("--expect-lock", lock, "--verify", str(stored))[0], 0)
            self.assertEqual(run("--out", str(output))[0], 2)
            self.assertEqual(run("--expect-lock", "0" * 64)[0], 2)
            self.candidate["calls"].pop()
            Path(paths[2]).write_text(json.dumps(self.candidate))
            self.assertEqual(run("--expect-lock", lock)[0], 3)
            self.assertEqual(run("--verify", str(stored))[0], 2)


if __name__ == "__main__":
    unittest.main()
