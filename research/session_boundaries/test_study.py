"""Regression checks for the design, path oracle and the two published examples."""

import copy
import json
import sys
import unittest
from collections import Counter
from itertools import pairwise, product
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "src"), str(ROOT)]

from design import MENU, circuit, cut, designs, transitions  # noqa: E402
from study import EDGES, Sample, trial_for, verify_example  # noqa: E402


class StudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = json.loads((HERE / "results.json").read_bytes())
        cls.designs = tuple(designs())

    def test_every_rotation_includes_each_ordered_edge_once(self):
        expected = Counter(product(MENU, repeat=2))
        self.assertEqual(len(self.designs), 512)
        for _, _, paths, _ in self.designs:
            self.assertEqual(Counter(edge for p in paths for edge in pairwise(p)), expected)
            self.assertEqual(sum(map(len, paths)) + len(MENU), 82)
            self.assertEqual(sorted(map(len, paths)), [7] * 6 + [8] * 4)

    def test_swap_controls(self):
        seen = set()
        for _, _, parent, children in self.designs:
            for (i, j, k), child in children:
                self.assertEqual([x for x in range(len(parent)) if parent[x] != child[x]], [i, j])
                self.assertEqual(parent[i][k], parent[j][k])
                self.assertEqual(child[i][k + 1 :], parent[j][k + 1 :])
                self.assertEqual(child[j][k + 1 :], parent[i][k + 1 :])
                self.assertEqual(transitions(parent), transitions(child))
                self.assertEqual(Counter(p[-1] for p in parent), Counter(p[-1] for p in child))
                for a, b in zip(parent, child, strict=True):
                    self.assertEqual([x[-1] for x in a], [x[-1] for x in b])
                for depth in range(8):
                    self.assertEqual(
                        Counter(p[depth] for p in parent if depth < len(p)),
                        Counter(p[depth] for p in child if depth < len(p)),
                    )
                key = tuple(sorted(child))
                self.assertNotIn(key, seen)
                seen.add(key)
        self.assertEqual(len(seen), 1098)

    def test_resets_and_cold_controls(self):
        pair = Sample().pair("matched", 1)
        packed = trial_for(pair, self.designs[0][2])
        isolated = trial_for(pair, EDGES)
        self.assertEqual(packed.calls_per_pass, 82)
        self.assertEqual(isolated.calls_per_pass, 136)
        self.assertEqual(packed.paths[:8], tuple((s,) for s in MENU))
        self.assertEqual(len(packed.paths), 18)
        self.assertEqual(len(isolated.paths), 72)
        self.assertEqual(transitions((("A1F",), ("B1F",))), Counter())

    def test_malformed_tour(self):
        with self.assertRaises(ValueError):
            cut(circuit(0), 64)
        with self.assertRaises(ValueError):
            cut(("A1F",) * 64, 0)

    def test_saved_examples(self):
        for key in ("example", "equal_count"):
            verify_example(self.results, key=key)
        sets = [
            {k for k, v in arm["verdicts"].items() if v == "fail"}
            for arm in self.results["equal_count"]["arms"]
        ]
        self.assertEqual([len(s) for s in sets], [7, 7])
        self.assertEqual(sets[0] ^ sets[1], {"v10", "v14"})

    def test_changed_evidence_is_rejected(self):
        changed = copy.deepcopy(self.results)
        changed["example"]["arms"][1]["trace"]["v14"][1][-1]["actual"] = "o00683"
        with self.assertRaisesRegex(ValueError, "Recorded witness differs"):
            verify_example(changed)


if __name__ == "__main__":
    unittest.main()
