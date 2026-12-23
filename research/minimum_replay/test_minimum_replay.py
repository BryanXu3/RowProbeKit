"""Standard-library tests. The independent exhaustive population audit is a separate command."""

import io
import json
import random
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from itertools import combinations, product
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "src"), str(ROOT)]


def data_for(rows, level="path"):
    return {
        "format": "minimum-replay/matrix-v1",
        "level": level,
        "faults": ["a", "b"],
        "clean": [],
        "gaps": [],
        "paths": [
            {"steps": list(path), "required": required, "verdicts": {"a": a, "b": b}}
            for path, required, a, b in rows
        ],
    }


def brute(data, goal, cap, reset):
    """Try raw subsets. This deliberately avoids the production bit encoding and row compression."""
    required = [r for r in data["paths"] if r["required"]]
    choices = sorted(
        [r for r in data["paths"] if not r["required"]], key=lambda r: (len(r["steps"]), r["steps"])
    )
    attempts = []
    for selected in product((False, True), repeat=len(choices)):
        rows = required + [r for r, take in zip(choices, selected, strict=True) if take]
        cost = sum(len(r["steps"]) + reset for r in rows)
        if cap is not None and cost > cap:
            continue
        signatures = ["".join(r["verdicts"][c] for r in rows) for c in data["faults"]]
        hits = sum("1" in sig for sig in signatures)
        split = sum(
            any(x + y in ("10", "01") for x, y in zip(a, b, strict=True))
            for a, b in combinations(signatures, 2)
        )
        paths = [r["steps"] for r in rows]
        rank = (-hits, -split if goal == "diagnose" else 0, cost, len(paths), [(len(p), p) for p in paths])
        attempts.append((rank, (cost, hits, split, paths)))
    return min(attempts)[1]


class SolverTest(unittest.TestCase):
    def test_randomized_exhaustive_subsets(self):
        from solver import Matrix, search

        randomizer = random.Random(307)
        for level, goal in product(("path", "step"), ("detect", "diagnose")):
            for case in range(50):
                data = data_for([], level)
                columns = [f"c{i}" for i in range(randomizer.randint(1, 5))]
                data["faults"] = columns
                reset = randomizer.randint(0, 3)
                for i in range(randomizer.randint(1, 8)):
                    steps = [f"x{i}"] * randomizer.randint(1, 4)
                    width = 1 if level == "path" else len(steps)
                    data["paths"].append(
                        {
                            "steps": steps,
                            "required": randomizer.random() < 0.2,
                            "verdicts": {c: "".join(randomizer.choices("0011?", k=width)) for c in columns},
                        }
                    )
                minimum = sum(len(row["steps"]) + reset for row in data["paths"] if row["required"])
                cap = minimum + randomizer.randint(0, 15) if case % 2 else None
                with self.subTest(case=case, level=level, goal=goal):
                    actual = search(Matrix.parse(data), goal, cap, reset).best()
                    observed = tuple(actual[key] for key in ("cost", "detected", "separated", "paths"))
                    self.assertEqual(observed, brute(data, goal, cap, reset))

    def test_unknown_is_neither_pass_nor_failure(self):
        from solver import Matrix, search

        matrix = Matrix.parse(data_for([("x", True, "1", "?"), ("y", False, "?", "1")]))
        answer = search(matrix).best()
        self.assertEqual(answer["detected"], 2)
        self.assertEqual(answer["unresolved"], [["a", "b"]])
        self.assertFalse(answer["complete"])
        self.assertTrue(search(matrix, "detect").best()["complete"])

    def test_multiple_steps_can_separate_a_shared_failure(self):
        from solver import Matrix, search

        a = data_for([("xy", False, "1", "1")])
        b = data_for([("xy", False, "10", "01")], "step")
        self.assertEqual(search(Matrix.parse(a)).best()["separated"], 0)
        self.assertEqual(search(Matrix.parse(b)).best()["separated"], 1)

    def test_reset_price_can_change_the_optimum(self):
        from solver import Matrix, search

        rows = [("x", False, "1", "0"), ("y", False, "0", "1"), ("zzz", False, "1", "1")]
        matrix = Matrix.parse(data_for(rows))
        self.assertEqual(search(matrix, "detect").best()["calls"], 2)
        answer = search(matrix, "detect", reset_cost=2).best()
        self.assertEqual((answer["sessions"], answer["calls"], answer["cost"]), (1, 3, 5))

    def test_cutoffs_never_return_a_false_optimum(self):
        from solver import Matrix, search

        matrix = Matrix.parse(
            data_for([("z", True, "0", "0"), ("x", False, "1", "0"), ("y", False, "0", "1")])
        )
        for options in (
            {"budget": 0},
            {"max_states": 1},
            {"max_work": 1},
            {"budget": True},
            {"reset_cost": -1},
        ):
            with self.assertRaises(ValueError):
                search(matrix, **options)
        with self.assertRaises(ValueError):
            search(matrix, budget=2).best(3)
        self.assertEqual(search(matrix, budget=2).best()["detected"], 1)

    def test_strict_inputs(self):
        from solver import Matrix, load

        base = data_for([("x", False, "1", "0")])
        row = base["paths"][0]
        changes = [
            {"required": 1},
            {"steps": []},
            {"steps": ["has space"]},
            {"steps": [1]},
            {"verdicts": {"a": "1"}},
            {"verdicts": {"a": "1", "b": "10"}},
            {"verdicts": {"a": "0", "b": False}},
            {"verdicts": {"a": "1", "b": "-"}},
            {"extra": 0},
        ]
        broken = [{**base, "paths": [{**row, **change}]} for change in changes]
        broken.extend(
            [
                {**base, "paths": [row, row]},
                {**base, "faults": []},
                {**base, "clean": ["a"]},
                {**base, "level": "event"},
                {**base, "faults": ["b"], "clean": ["a"]},
                {**base, "faults": ["b"], "gaps": ["a"]},
                {**base, "other": True},
            ]
        )
        for data in broken:
            with self.subTest(data=data), self.assertRaises(ValueError):
                Matrix.parse(data)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "duplicate.json"
            path.write_text('{"x":{"y":1,"y":2}}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                load(path)

    def test_cli_partial_and_invalid_exits(self):
        from solver import main

        with redirect_stdout(io.StringIO()) as output:
            code = main([str(HERE / "matrix.json"), "--budget", "21", "--require-all"])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(output.getvalue())["separated"], 35)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
            main([str(HERE / "matrix.json"), "--budget", "7"])
        self.assertEqual(exc.exception.code, 2)


class IntegrationTest(unittest.TestCase):
    def test_native_conversion(self):
        from example import reports
        from from_history import convert
        from solver import Matrix, search

        for level in ("path", "step"):
            table = Matrix.parse(convert(reports(), level))
            self.assertEqual(len(table.rows), 39)
            self.assertEqual(sum(r.required for r in table.rows), 3)
            result = search(table).best()
            self.assertTrue(result["complete"])
            self.assertEqual(result["calls"], 8)
            self.assertEqual(result["reviews"], ["missing"])

    def test_mixed_or_unstable_receipts_rejected(self):
        from example import reports
        from from_history import convert

        items = list(reports())
        changed = deepcopy(items)
        changed[1][1]["plan_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "different references"):
            convert(changed, "path")
        modified = deepcopy(items)
        modified[2][1]["paths"][0]["after"][1][0]["origin"] = "match"
        with self.assertRaisesRegex(ValueError, "nondeterministic"):
            convert(modified, "step")
        with self.assertRaisesRegex(ValueError, "unique"):
            convert([items[0], items[0]], "path")

    def test_missing_call_rejected(self):
        from from_history import convert

        from rowprobekit import HistoryTrial, denied, unavailable

        trial = HistoryTrial(
            {
                "format": "rowprobekit/history-plan-v1",
                "name": "incomplete",
                "steps": [{"id": "block", "request": {}, "deny": True}],
                "depth": 1,
            }
        )
        report = trial.compare(lambda: lambda req: denied(), lambda: lambda req: unavailable())
        with self.assertRaisesRegex(ValueError, "incomplete replay"):
            convert([("faults", report)], "path")

    def test_winner_replays(self):
        from solver import load

        from run import verify_replays

        results = load(HERE / "results.json")
        verify_replays(results, oscar=False)
        self.assertEqual(
            {name: plan["calls"] for name, plan in results["plans"].items()},
            {"detect": 14, "diagnose": 22, "step": 15},
        )

    def test_replay_rejects_modified_cost(self):
        from solver import load

        from run import verify_replays

        results = load(HERE / "results.json")
        results["plans"]["diagnose"]["calls"] = 21
        with self.assertRaisesRegex(ValueError, "Stored plan"):
            verify_replays(results, oscar=False)

    def test_independent_certificate_and_tamper(self):
        from audit import Oracle, audit, check_matrix, read

        self.assertEqual(audit(HERE, False), read(HERE / "certificate.json"))
        modified = read(HERE / "matrix.json")
        modified["paths"][0]["verdicts"]["v01"] = "1"
        with self.assertRaisesRegex(ValueError, "Replayed"):
            check_matrix(modified, Oracle(), "path")


if __name__ == "__main__":
    unittest.main()
