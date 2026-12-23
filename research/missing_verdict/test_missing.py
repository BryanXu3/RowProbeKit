"""Check the public evaluator, replay selection and independent erasure reconstruction."""

import io
import json
import random
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from itertools import combinations
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
# Let the earlier standalone tests retain their unqualified run and audit imports.
sys.path[:0] = [str(HERE.parent / "minimum_replay"), str(ROOT / "src"), str(ROOT)]
sys.path.append(str(HERE))


def read(name):
    return json.loads((HERE / name).read_bytes())


def direct(data, erased):
    """Use only the actually available cells. Do not inspect precomputed support counts."""
    faults = data["faults"]
    names = [None, *faults]
    n = sum(map(len, data["paths"]))
    cells = {None: "0" * n, **data["signatures"]}
    unresolved, missed = [], []
    for a, b in combinations(names, 2):
        if all(
            i in erased or x == y or "?" in (x, y)
            for i, (x, y) in enumerate(zip(cells[a], cells[b], strict=True))
        ):
            if a is None:
                missed.append(b)
            else:
                unresolved.append((a, b))
    return set(missed), set(unresolved)


class EvaluatorTest(unittest.TestCase):
    def test_unknown_is_not_pass(self):
        from erase import evaluate

        data = read("example.json")
        report = evaluate(data)
        self.assertEqual(report["summary"]["unsafe_positions"], [4])
        self.assertEqual(report["erasures"][3]["unresolved"], [["stale", "carry"]])
        self.assertEqual(report["erasures"][3]["missed"], [])
        data["signatures"]["carry"] = "00011"
        self.assertTrue(evaluate(data)["summary"]["preserves_all"])

    def test_existing_ambiguity_never_resolves(self):
        from erase import evaluate

        data = read("example.json")
        data["signatures"]["carry"] = "?????"
        report = evaluate(data)
        self.assertEqual(report["summary"]["safe_positions"], 0)
        self.assertIsNone(report["summary"]["guaranteed_erasures"])
        self.assertEqual(report["baseline"]["missed"], ["carry"])
        self.assertEqual(len(report["baseline"]["unresolved"]), 2)

    def test_random_ternary_matrices_and_exhaustive_loss_sets(self):
        from erase import FORMAT, evaluate

        rng = random.Random(629)
        for case in range(200):
            n = rng.randint(1, 8)
            faults = [f"v{i}" for i in range(rng.randint(1, 5))]
            data = {
                "format": FORMAT,
                "faults": faults,
                "clean": [],
                "gaps": [],
                "paths": [["x"] * n],
                "signatures": {c: "".join(rng.choices("0011?", k=n)) for c in faults},
            }
            with self.subTest(case=case):
                result = evaluate(data)
                for i, row in enumerate(result["erasures"]):
                    missed, unresolved = direct(data, {i})
                    self.assertEqual(set(row["missed"]), missed)
                    self.assertEqual(set(map(tuple, row["unresolved"])), unresolved)
                    self.assertEqual(row["safe"], not missed and not unresolved)
                first_bad = next(
                    k
                    for k in range(n + 1)
                    if any(any(direct(data, slots)) for slots in combinations(range(n), k))
                )
                self.assertEqual(result["summary"]["minimum_distance"], first_bad)
                self.assertEqual(
                    result["summary"]["guaranteed_erasures"], first_bad - 1 if first_bad else None
                )

    def test_repeated_raw_paths_are_separately_priced(self):
        from erase import evaluate

        data = read("example.json")
        data["paths"] *= 2
        data["signatures"] = {code: bits * 2 for code, bits in data["signatures"].items()}
        result = evaluate(data)
        self.assertEqual(result["summary"]["calls"], 10)
        self.assertEqual(result["summary"]["sessions"], 4)
        self.assertTrue(result["summary"]["preserves_all"])

    def test_reject_malformed_and_mislabeled_input(self):
        from erase import evaluate

        data = read("example.json")
        broken = [
            {"paths": [[]]},
            {"paths": [["bad name"]]},
            {"paths": [[1]]},
            {"paths": [["a"] * 6145]},
            {"faults": []},
            {"clean": ["stale"]},
            {"gaps": ["fixed"]},
            {"extra": 3},
            {"format": "another-format"},
            {"signatures": {}},
        ]
        for key, value in (
            ("stale", "1000"),
            ("swapped", "0011-"),
            ("carry", False),
            ("fixed", "0000?"),
            ("untraced", "10101"),
            ("unknown", "00000"),
        ):
            broken.append({"signatures": {**data["signatures"], key: value}})
        for change in broken:
            with self.assertRaises(ValueError):
                evaluate({**data, **change})

    def test_cli_status_and_duplicate_fields(self):
        from erase import main

        args = [str(HERE / "results.json"), "--plan", "nominal", "--require-safe"]
        with redirect_stdout(io.StringIO()) as result:
            self.assertEqual(main([*args, "--position", "14"]), 1)
        self.assertEqual(json.loads(result.getvalue())["missed"], ["v01"])
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
            main([*args, "--position", "0"])
        self.assertEqual(exc.exception.code, 2)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "duplicate.json"
            path.write_text('{"x":{"y":1,"y":2}}', encoding="utf-8")
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
                main([str(path)])
            self.assertEqual(exc.exception.code, 2)

    def test_existing_solver_selection(self):
        from erase import evaluate, from_matrix

        matrix = read("../minimum_replay/steps.json")
        plan = read("../minimum_replay/results.json")["plans"]["step"]
        result = evaluate(from_matrix(matrix, plan))
        self.assertEqual(result["erasures"], read("results.json")["plans"]["nominal"]["erasures"])
        for change in ({"level": "path"}, {"paths": plan["paths"][1:]}, {"signatures": {}}):
            with self.assertRaises(ValueError):
                from_matrix(matrix, {**plan, **change})
        with self.assertRaises(ValueError):
            from_matrix(read("../minimum_replay/matrix.json"))


class StudyTest(unittest.TestCase):
    def test_count_profiles_compose(self):
        from measure import PENDING, combine, profile

        rng = random.Random(19)
        for _ in range(200):
            a = {c: "".join(rng.choices("01", k=4)) for c in PENDING}
            b = {c: "".join(rng.choices("01", k=5)) for c in PENDING}
            expected = profile({c: a[c] + b[c] for c in PENDING})
            self.assertEqual(combine(profile(a), profile(b)), expected)

    def test_shared_singletons_need_more_than_pair_counts(self):
        from frontier import signature_profile

        first = (0b0000, 0b1000, 0b0110, 0b1110)
        second = (0b0000, 0b1000, 0b0110, 0b0111)

        def counts(values):
            return tuple(min(2, (a ^ b).bit_count()) for a, b in combinations(values, 2))

        self.assertEqual(counts(first), counts(second))
        self.assertEqual(len(signature_profile(first)[1]), 1)
        self.assertEqual(len(signature_profile(second)[1]), 2)

    def test_profile_union_matches_concatenation(self):
        from frontier import signature_profile, union

        rng = random.Random(202)
        for _ in range(200):
            a = [rng.randrange(8) for _ in range(8)]
            b = [rng.randrange(8) for _ in range(8)]
            combined = [(x << 3) | y for x, y in zip(a, b, strict=True)]
            self.assertEqual(union(signature_profile(a), signature_profile(b)), signature_profile(combined))

    def test_frontier_witnesses(self):
        from erase import FORMAT, evaluate

        labels = read("results.json")
        rows = read("frontier.json")["frontier"]
        self.assertEqual([row["unsafe_count"] for row in rows], [4, 2, 2, 2, 1, 0])
        for row in rows:
            data = {
                "format": FORMAT,
                **{k: labels[k] for k in ("faults", "clean", "gaps")},
                "paths": row["paths"],
                "signatures": row["signatures"],
            }
            report = evaluate(data)
            self.assertTrue(report["baseline"]["safe"])
            self.assertEqual(report["summary"]["unsafe_positions"], row["unsafe_positions"])
            self.assertLessEqual(report["summary"]["calls"], row["budget"])

    def test_optimizer_uses_full_price_and_repetition(self):
        from measure import ALL, optimize

        rows = {(ALL, 0): ("first", "second"), (ALL, ALL): tuple("abcde")}
        with self.assertRaisesRegex(ValueError, "explicit native"):
            optimize(rows, limit=5)
        rows[(ALL, ALL)] = tuple("abc")
        selected, stats, _ = optimize(rows, limit=5)
        self.assertEqual(selected, (tuple("abc"),))
        self.assertEqual([r["successful"] for r in stats], [0, 0, 0, 1])

    def test_neighbor_preserves_nominal_partition(self):
        from measure import PENDING, profile

        plans = read("results.json")["plans"]
        robust, neighbor = plans["robust"], plans["neighbor"]
        changes = [
            i
            for i, (a, b) in enumerate(
                zip(sum(robust["paths"], []), sum(neighbor["paths"], []), strict=True), 1
            )
            if a != b
        ]
        self.assertEqual(changes, [17])
        first, second = [
            profile({c: plan["signatures"][c][-6:] for c in PENDING}) for plan in (robust, neighbor)
        ]
        self.assertEqual(first[0], second[0])
        self.assertNotEqual(first[1], second[1])
        self.assertEqual(neighbor["summary"]["unsafe_positions"], [20])
        self.assertTrue(robust["summary"]["preserves_all"])

    def test_native_replays_and_tamper(self):
        from research.missing_verdict.run import verify

        data = read("results.json")
        verify(data, False)
        data["plans"]["nominal"]["erasures"][13]["missed"] = []
        with self.assertRaisesRegex(ValueError, "failed native replay"):
            verify(data, False)

    def test_independent_plan_verifier_rejects_false_safe_claim(self):
        from research.missing_verdict.audit import Raw, check_plan

        data = read("results.json")
        plan = deepcopy(data["plans"]["neighbor"])
        plan["erasures"][-1]["safe"] = True
        with self.assertRaisesRegex(ValueError, "position-by-position"):
            check_plan(Raw(), plan)


if __name__ == "__main__":
    unittest.main()
