"""Verify the outbox accounting and exercise the transaction boundary in a fresh process."""

import os
import subprocess
import sys
import unittest
from copy import deepcopy
from importlib.util import find_spec

from integrations.oscar_commits.database import open_ledger
from integrations.oscar_commits.outbox import ROOT, _Outbox, check_rows, evaluate
from integrations.oscar_freshness.service import windows
from rowprobekit import load


class OutboxTests(unittest.TestCase):
    def test_published_costs_and_outcomes(self):
        data = load(ROOT / "outbox.json")
        entries = windows()
        check_rows(data, entries)
        for case, path in (
            ("commit", ("before", "hidden")),
            ("commit", ("after", "stale")),
            ("retry", ("interrupted", "changed")),
            ("retry", ("outbox_sql", "selects")),
            ("retry", ("selects",)),
            ("rollback", ("event_count",)),
            ("rollback", ("outbox_sql", "inserts")),
        ):
            modified = deepcopy(data)
            row = modified["cases"][case]
            for key in path[:-1]:
                row = row[key]
            row[path[-1]] += 1
            with self.subTest(case=case, field=path), self.assertRaises(ValueError):
                check_rows(modified, entries)

    @unittest.skipUnless(find_spec("django") and find_spec("oscar"), "Requires the Oscar integration")
    def test_real_ledger_and_failed_stage(self):
        project = ROOT.parents[1]
        for check in ("exercise_schedule", "exercise_stage_failure"):
            with self.subTest(check=check):
                subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        "-c",
                        "from integrations.oscar_commits.test_outbox import OutboxTests\n"
                        f"OutboxTests().{check}()",
                    ],
                    cwd=project,
                    env={**os.environ, "PYTHONPATH": str(project / "src")},
                    check=True,
                    timeout=120,
                )

    def exercise_schedule(self):
        data = evaluate([(1, 100, 200), (5, 300, 300)])
        commit, retry, rollback = (data["cases"][name] for name in ("commit", "retry", "rollback"))
        self.assertEqual((data["initial"], data["final"]), (6, 10))
        self.assertEqual(commit["before"], {"stale": 2, "changed": 1, "hidden": 1})
        self.assertEqual((commit["after"]["stale"], retry["after"]["stale"]), (0, 0))
        self.assertEqual((retry["event_count"], retry["deliveries"], retry["acks"]), (2, 4, 2))
        self.assertEqual(retry["selects"] - commit["selects"], 2)
        self.assertEqual(retry["outbox_sql"], {"inserts": 2, "selects": 6, "deletes": 2})
        self.assertEqual(
            (rollback["callbacks"], rollback["event_count"], rollback["deliveries"]), (0, 0, 0)
        )

    def exercise_stage_failure(self):
        ledger = open_ledger([(1, 100, 200)])
        box = _Outbox()
        seen = []

        def interrupted():
            self.assertEqual(ledger.count(), 2)
            box.stage(1)
            raise RuntimeError("interrupted before commit")

        with self.assertRaisesRegex(RuntimeError, "interrupted before commit"):
            ledger.place(1, lambda: seen.append(1), stage=interrupted)
        self.assertEqual((ledger.count(), ledger.inserts, seen, box.poll()), (1, 1, [], None))
        with self.assertRaises(ValueError):
            box.stage(1)
        ledger.place(1, lambda: seen.append(1), stage=lambda: box.stage(1))
        self.assertEqual((ledger.count(), ledger.inserts, seen), (2, 2, [1]))
        event = box.poll()
        self.assertEqual(event[1], 1)
        self.assertEqual(event, box.poll())
        box.ack(event)
        self.assertIsNone(box.poll())
        with self.assertRaises(ValueError):
            box.ack(event)


if __name__ == "__main__":
    unittest.main()
