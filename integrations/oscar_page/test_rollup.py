"""Offline regression checks for aggregation, scope, exports and the stored results."""

import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from rowprobekit import load

from . import rollup
from .test_contracts import QUANTITIES, _job, _page


def page():
    response = _page()
    response.selects = 13
    response.line_columns = ("order_id", "units")
    response.line_rows = (("o002", 9), ("o001", 12))
    return response


def compare(a, b):
    return rollup.score([_job()], [[a], [b]], {**QUANTITIES, "o003": [2]})


class RollupTests(unittest.TestCase):
    def test_scope_does_not_depend_on_shown_count(self):
        response = page()
        response.line_rows += (("o003", 2),)
        record = compare(page(), response)
        self.assertEqual((record["outside"], record["scope_fail"], record["display_fail"]), (1, 1, 0))
        self.assertEqual(rollup.receipt("history", record)["verdict"], "fail")
        response.line_rows = (("o002", 9),)
        record = compare(page(), response)
        self.assertEqual((record["scope_fail"], record["outside"]), (1, 0))
        self.assertEqual(rollup.receipt("sum", record)["verdict"], "fail")

    def test_wrong_values_count_even_if_the_template_hides_them(self):
        a = page()
        a.line_rows = (("o002", 9), ("o001", 3))
        record = compare(a, page())
        self.assertEqual((record["wrong_orders"], record["wrong_groups"], record["scope_fail"]), (0, 1, 0))
        self.assertEqual(rollup.receipt("sum", record)["verdict"], "fail")
        a.html = a.html.replace(">12<", ">3<")
        record = compare(a, a)
        self.assertEqual(
            (record["wrong_orders"], record["wrong_groups"], record["display_fail"]), (1, 2, 1)
        )

    def test_no_inference_from_missing_or_ambiguous_observations(self):
        for key, value in (
            ("line_rows", ()),
            ("line_rows", (("o002", 9), ("o002", 9))),
            ("line_rows", (("o002", True),)),
            ("line_rows", (("unknown", 7),)),
            ("line_columns", ("order_id", "units", "price")),
            ("line_selects", 2),
            ("delivered", ("o002", "o001")),
            ("status", 403),
        ):
            changed = page()
            setattr(changed, key, value)
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                compare(page(), changed)
        with self.assertRaises(ValueError):
            rollup.score([_job()], [[page()]], QUANTITIES)

    def test_download_omits_ledger_values_and_rejects_wrong_mode(self):
        record = compare(page(), page())
        result = rollup.receipt("sum", record)
        self.assertEqual(result["verdict"], "pass")
        text = json.dumps(result)
        self.assertNotIn("o001", text)
        self.assertNotIn("1,002.04", text)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "result.json"
            path.write_text(text, encoding="utf-8")
            rollup.verify_file(path, result)
            with self.assertRaises(ValueError):
                rollup.verify_file(path, rollup.receipt("count", record))

    def test_reconstruct_totals_without_a_database(self):
        archive = rollup.validate(load(rollup.ROOT / "rollup.json"))
        sample = archive["example"]
        self.assertEqual((sample["sum"]["shown"], sample["count"]["shown"]), (50, 2))
        self.assertEqual((sample["sum"]["fetched"], sample["history"]["fetched"]), (20, 22))
        for section, method, key, value in (
            ("methods", "sum", "wrong_orders", False),
            ("methods", "history", "outside", 0),
            ("methods", "count", "wrong_groups", 913),
            ("example", "history", "used", 2),
        ):
            changed = deepcopy(archive)
            changed[section][method][key] = value
            with self.assertRaises(ValueError):
                rollup.validate(changed)
