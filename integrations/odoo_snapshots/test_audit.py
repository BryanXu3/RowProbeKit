"""Check the frozen protocol, counterexamples, evidence removal and CLI handoff."""

import json
import subprocess
import sys
import unittest
from collections import Counter
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from integrations.odoo_snapshots import audit, consumer, run  # noqa: E402
from integrations.odoo_snapshots.design import HERE  # noqa: E402
from rowprobekit import check_allocation_snapshots  # noqa: E402


class SnapshotReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reads = audit.read(HERE / "observations.json")
        cls.results = audit.checked()
        cls.cases = cls.results["cases"]

    def test_all_predictions_match_the_real_writer_and_downloads(self):
        audit.same(consumer.score(self.reads["runs"]), self.results, "writer")
        counts = Counter()
        for name, case in self.cases.items():
            for key, reports in case["reports"].items():
                for mask, report in reports.items():
                    policy, writer = audit.inputs(self.results, name, key, mask)
                    actual = check_allocation_snapshots(
                        snapshots=policy["snapshots"], outputs=writer["outputs"]
                    )
                    audit.same(actual, report, f"{name} {key} {mask}")
                    counts[report["verdict"]] += 1
        self.assertEqual(counts, {"pass": 4, "review": 62, "fail": 46})

    def test_even_the_count_misses_two_mixed_exports(self):
        bad = []
        for name, case in self.cases.items():
            self.assertEqual(case["allocation"]["pairs"], ["match"] * 6)
            self.assertEqual([row["amount"] for row in case["outputs"]], [2751, 2750])
            report = case["reports"]["either"]["none"]
            if report["verdict"] == "fail":
                bad.append(case["units"])
                self.assertEqual(report["reason"], "NO_COMMON_SNAPSHOT")
                self.assertTrue(all(item["conflict"] is not None for item in report["candidates"]))
            else:
                self.assertIn(name, {"before", "retry", "restored"})
        self.assertEqual(bad, [5, 4, 3, 4])

    def test_withdrawing_approval_differs_from_hiding_evidence(self):
        before = self.cases["before"]["reports"]
        mixed = self.cases["mixed"]["reports"]
        self.assertEqual(before["either"]["none"]["verdict"], "pass")
        self.assertEqual(before["edited"]["none"]["reason"], "NO_ACTIVE_MATCH")
        self.assertEqual(before["edited"]["ABC"]["reason"], "UNKNOWN_EVIDENCE")
        self.assertEqual(mixed["either"]["A"]["eligible"], [1])
        self.assertEqual(mixed["either"]["A"]["verdict"], "review")
        self.assertEqual(mixed["either"]["C"]["verdict"], "fail")
        self.assertEqual(mixed["edited"]["BC"]["verdict"], "fail")

    def test_repeated_content_cannot_attest_exact_origin(self):
        for mask, count in (("none", 2), ("ABC", 7)):
            docs = audit.inputs(self.results, "before", "either", mask)
            self.assertEqual(audit.verify(self.results, docs)[0], count)
            docs[1]["outputs"][0]["amount"] = 2751.0
            with self.assertRaises(ValueError):
                audit.verify(self.results, docs)

    def test_altered_reads_write_order_or_decisions_fail_independent_audit(self):
        for path, value in (
            (("calls", "sale.order.write"), True),
            (("steps", 1, "lines", 0, "source"), "B"),
            (("steps", 5, "offset"), 2),
            (("steps", 4, "lines"), ["B", "C", "A"]),
            (("steps", 8, "lines", 2, "discount_pct"), 0),
            (("steps", 15, "lines", 2, "quantity"), 2),
        ):
            modified = deepcopy(self.reads)
            entry = modified["runs"][0]
            for key in path[:-1]:
                entry = entry[key]
            entry[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                audit.check_data(modified, self.results)
        for path, value in (
            (("policies", "edited", 0, "active"), True),
            (("cases", "balanced", "units"), 4.0),
            (("cases", "reverse", "outputs", 1, "parts", 0, "facts", "quantity"), 2),
            (("cases", "mixed", "reports", "either", "A", "verdict"), "pass"),
            (("cases", "mixed", "reports", "either", "C", "candidates", 0, "conflict"), None),
        ):
            modified = deepcopy(self.results)
            entry = modified
            for key in path[:-1]:
                entry = entry[key]
            entry[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                audit.check_data(self.reads, modified)

    def test_changed_browser_data_or_reused_directory_rejected(self):
        with TemporaryDirectory() as temp:
            destination = Path(temp) / "fresh"
            run.save(destination, self.reads, self.results)
            with self.assertRaises(FileExistsError):
                run.save(destination, self.reads, self.results)
            script = destination / "evidence.js"
            script.write_bytes(script.read_bytes() + b" ")
            with self.assertRaises(ValueError):
                audit.checked(destination)

    def test_example_files_round_trip_through_both_clis(self):
        def invoke(*args, status=0):
            result = subprocess.run(
                [sys.executable, "-ISB", *args], capture_output=True, text=True, timeout=10, check=False
            )
            self.assertEqual(result.returncode, status, result.stderr)
            return result.stdout

        with TemporaryDirectory() as temp:
            for case, mask, code in (("mixed", "A", 3), ("balanced", "none", 1), ("retry", "none", 0)):
                folder = Path(temp) / case
                invoke(HERE / "audit.py", "--export", case, "--hide", mask, "--out", folder)
                docs = [folder / name for name in ("policy.json", "writer.json")]
                invoke(HERE / "audit.py", "--verify", *docs, status=code)
                report = invoke(ROOT / "run.py", "snapshots", *docs, "--json", status=code)
                audit.same(json.loads(report), self.cases[case]["reports"]["either"][mask], "CLI report")
                docs[1].write_text('{"additional": 1, "additional": 2}', encoding="utf-8")
                invoke(HERE / "audit.py", "--verify", *docs, status=2)
                invoke(ROOT / "run.py", "snapshots", *docs, status=2)


if __name__ == "__main__":
    unittest.main()
