"""Small direct replays and negative controls for the transfer study."""

import json
import sys
import unittest
from collections import Counter
from copy import deepcopy
from itertools import islice, product
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))

from research.trigger_sets.transfer import run


class TransferTests(unittest.TestCase):
    def setUp(self):
        self.orders = run.Orders()

    def test_selection_consults_only_the_training_handler(self):
        train, _, word = run.EXAMPLE
        with patch.object(self.orders, "first", wraps=self.orders.first) as observed:
            choice = run.choose(self.orders, train, word)
        self.assertGreater(observed.call_count, 1)
        self.assertEqual({call.args[0] for call in observed.call_args_list}, {train})
        self.assertEqual(choice.shortest, ("A2F", "A1D", "B1F"))
        self.assertEqual(choice.minima, (choice.shortest, ("A2F", "B1D", "B1F")))
        for code in ("v03", "v09"):  # clean and missing evidence
            self.assertIsNone(run.choose(self.orders, code, word))
        for pair in ((train, train), (train, "other"), ("v09", train)):
            with self.assertRaises(ValueError):
                run.example(self.orders, *pair, word)

    def test_both_minima_drop_the_later_wrong_origin(self):
        replay = run.example(self.orders, *run.EXAMPLE)
        self.assertEqual(replay, json.loads(run.SNAPSHOT.read_bytes())["example"])
        self.assertEqual(replay["training_first_failure"], 6)
        results = replay["results"]
        finding = {"path": replay["session"], "at": 7, "reply": "match", "origin": "different"}
        for name in ("original", "combined"):
            self.assertEqual(results[name]["gate"], "fail")
            self.assertEqual(results[name]["findings"], [finding])
        self.assertEqual(results["minimal"], {"gate": "pass", "findings": [], "calls": 56})

    def test_early_error_counts_even_with_a_clean_endpoint(self):
        word = tuple("A1D A1D A2F A1D B1D A1D B1F A1F".split())
        row = run.example(self.orders, "v01", "v05", word)
        self.assertEqual(row["training_first_failure"], 8)
        original = row["results"]["original"]
        self.assertEqual([x["at"] for x in original["findings"]], [7])
        self.assertEqual(original["gate"], "fail")
        self.assertEqual(row["results"]["minimal"]["gate"], "pass")

    def test_missing_origin_requires_review(self):
        word = tuple("A1D A1D A2F B1D B2F B2D B2D B2F".split())
        results = run.example(self.orders, "v01", "v02", word)["results"]
        self.assertEqual(results["original"]["gate"], "review")
        self.assertEqual(results["original"]["findings"][0]["origin"], "missing")
        self.assertEqual(results["minimal"]["gate"], "pass")
        self.assertEqual(results["combined"]["gate"], "review")

    def test_singleton_control_projection_and_duplicate_full_path(self):
        path = ("A1F", "B1D")
        schedules = run.plans(run.choose(self.orders, "v04", path))
        self.assertEqual(schedules["minimal"], run.COLD)
        self.assertEqual(schedules["minimal_trial"], (("A1F",),))
        gates = run.example(self.orders, "v04", "v11", path)["results"]
        self.assertEqual(gates["minimal"]["gate"], "fail")
        self.assertEqual(gates["minimal_trial"]["gate"], "pass")
        both = run.plans(run.choose(self.orders, "v01", ("A1F", "B1F")))
        self.assertEqual(both["combined"], both["original"])

    def test_repeat_controls_at_batch_boundary(self):
        words = tuple(islice(product(run.MENU, repeat=4), 513))
        self.assertEqual(run.calls_for(run.COLD), 32)
        self.assertEqual(run.calls_for(run.COLD + words[:512]), 4 * (8 + 512 * 4))
        self.assertEqual(run.calls_for(run.COLD + words), 4 * (16 + 513 * 4))

    def test_shared_prefix_reuse_agrees_with_separate_trials(self):
        train, _, word = run.EXAMPLE
        catalog = tuple(run.choose(self.orders, train, path) for path in (word, word[:-1]))
        traces, _ = run.collect(self.orders, catalog)
        study = run.tabulate(catalog, traces)
        self.assertEqual(study["by_training_handler"][train]["prefixes"], 1)
        self.assertEqual((study["comparisons"], study["pooled_comparisons"]), (26, 13))
        for name in run.POLICIES:
            separate = [run.plans(choice)[name] for choice in catalog]
            pooled = tuple(dict.fromkeys(separate[0] + separate[1]))
            for section, plans in (("policies", separate), ("pooled", [pooled])):
                actual = Counter()
                for held in set(run.CODES) - {train}:
                    for paths in plans:
                        result, calls = run.compare(self.orders, held, paths)
                        actual[result["verdict"]] += 1
                        actual["calls"] += calls
                for field in ("fail", "review", "pass", "calls"):
                    self.assertEqual(study[section][name][field], actual[field])

    def test_native_oracle_catches_bad_cells_counts_costs_and_transitions(self):
        train, held, word = run.EXAMPLE
        catalog = (run.choose(self.orders, train, word),)
        traces, _ = run.collect(self.orders, catalog)
        self.assertNotIn(train, traces)
        report = run.tabulate(catalog, traces)
        self.assertEqual(report["comparisons"], 13)
        run.verify(self.orders, catalog, traces, report)
        for section, field in (("policies", "fail"), ("pooled", "calls"), ("policies", "fail_to_pass")):
            wrong = deepcopy(report)
            wrong[section]["minimal"][field] += 1
            with self.assertRaises(ValueError):
                run.verify(self.orders, catalog, traces, wrong)
        traces[held][word] = ("pass",) * len(word)
        with self.assertRaisesRegex(ValueError, "cells disagree"):
            run.verify(self.orders, catalog, traces, report)


if __name__ == "__main__":
    unittest.main()
