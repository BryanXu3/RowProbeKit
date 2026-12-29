"""Fresh-process Oscar controls, including synthetic groups larger than the ledger's pairs."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from integrations.oscar_page.amounts import coverage_study as study


class TemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client, cls.ledger = study.run.open_fixture()
        cls.job = SimpleNamespace(page=1, pages=2, bills=cls.ledger[:20])

    def capture(self, start):
        mapping = (*start, *range(len(start), 20))
        return study.capture(self.job, self.ledger, (self.client, self.client), mapping, True)

    def test_three_cycle_and_disjoint_swap(self):
        from django.db import connection

        count = 0

        def tally(statement):
            nonlocal count
            count += statement.lstrip().upper().startswith("SELECT ")

        connection.connection.set_trace_callback(tally)
        try:
            result = self.capture((1, 3, 2, 0, 5, 4))
        finally:
            connection.connection.set_trace_callback(None)
        self.assertEqual([r[2] for r in result.cells[:6]], [2, 4, 3, 1, 6, 5])
        self.assertEqual(count, result.plain + result.observed)
        self.assertEqual(result.plain, 32)
        self.assertEqual(len(result.erased), 19)
        self.assertEqual(result.erased[0][0], ("unknown", "event_count", None))
        self.assertEqual(study.mismatches(result.erased[0], range(20)), {1, 3, 4, 5})

    def test_reuse_can_leave_no_failure_after_one_loss(self):
        row = self.capture((0, 0))
        self.assertEqual(study.mismatches(row.cells, range(20)), {1})
        self.assertEqual(study.mismatches(row.erased[1], range(20)), set())
        self.assertEqual(row.erased[1][1], ("unknown", "event_count", None))
        self.assertEqual(study.mismatches(row.erased[0], range(20)), {1})

    def test_failed_injection_restores_the_template(self):
        from django.template.base import VariableNode

        before = VariableNode.render
        for mapping in ((0,), (0, -1), (21, 0), (True, 1)):
            with self.assertRaises(ValueError):
                if len(mapping) == 1:
                    study.run.request(self.client, self.ledger, 1, "mapping", True, source_map=mapping)
                else:
                    self.capture(mapping)
            self.assertIs(VariableNode.render, before)
        self.assertEqual(study.run.condition(self.client, self.ledger, 1, "native")["verdict"], "pass")


if __name__ == "__main__":
    unittest.main()
