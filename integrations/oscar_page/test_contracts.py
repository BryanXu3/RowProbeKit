"""Portable controls for the store results. No Django, network, or browser is needed."""

import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from integrations.oscar_orders.business import Sample
from rowprobekit import canonical, load

from . import fields, measure, study
from .contents import verify_html

HTML = """<table class="table table-striped table-bordered"><tr><th>Order</th></tr>
<tr><td><a href="/accounts/orders/o001/">o001</a></td><td>12</td><td>£1,002.04</td><td>..</td></tr>
<tr><td><a href="/accounts/orders/o002/">o002</a></td><td>9</td><td>£0.60</td><td>..</td></tr></table>
<a class="page-link" href="?page=2">next</a>"""
BILLS = ({"order": "o001", "pence": 100204}, {"order": "o002", "pence": 60})
QUANTITIES = {"o001": [3, 3, 6], "o002": [9]}


def _job():
    return study.Visit("b001", 1, 2, BILLS, ("o003",))


def _page():
    return SimpleNamespace(
        html=HTML,
        status=200,
        order_selects=2,
        count_selects=1,
        line_selects=1,
        delivered=("o001", "o002"),
        line_columns=("order_id", "quantity", "id"),
        line_rows=(("o002", 9), ("o001", 6), ("o001", 3), ("o001", 3)),
    )


class NativeContracts(unittest.TestCase):
    def test_header_links_order_amount_and_page(self):
        page = _page()
        self.assertEqual(verify_html(page, BILLS, 1, 2), 2)
        for field, replacement in (
            ("o001/", "o002/"),
            (">o002<", ">o001<"),
            ("1,002", "1002"),
            ("page=2", "page=1"),
            ("<td>12</td>", ""),
            ("</table>", ""),
            ("table-striped", "plain"),
            ("</table>", "</table>" + HTML),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                page.html = HTML.replace(field, replacement)
                verify_html(page, BILLS, 1, 2)
        page.html = HTML
        with self.assertRaises(ValueError):
            verify_html(page, BILLS[::-1], 1, 2)
        page.status = 302
        with self.assertRaises(ValueError):
            verify_html(page, BILLS, 1, 2)

    def test_detail_identity_and_multiplicity_even_on_correct_totals(self):
        page = _page()
        fields.verify_items(_job(), page, QUANTITIES)
        fields._observation(_job(), page, QUANTITIES, "lean")
        for key, value in (
            ("line_columns", ("id", "order_id", "quantity", "title")),
            ("line_columns", ("id", "quantity", "quantity")),
            ("line_selects", 2),
            ("line_rows", (("o001", 12), ("o002", 9))),
            ("line_rows", (("o003", 9), ("o001", 6), ("o001", 3), ("o001", 3))),
            ("delivered", ("o002", "o001")),
        ):
            page = _page()
            setattr(page, key, value)
            with self.subTest(key=key), self.assertRaises(ValueError):
                fields._observation(_job(), page, QUANTITIES, "lean")
        page = _page()
        page.html = HTML.replace(">12<", ">9<")
        with self.assertRaises(ValueError):
            fields.verify_items(_job(), page, QUANTITIES)

    def test_required_optional_preload_and_wrong_owner(self):
        job = _job()
        cases = (
            ("exact", job.current, "pass"),
            ("next", job.current + job.following, "pass"),
            ("partial", job.current[1:], "fail"),
            ("unrelated", job.current + ("o004",), "fail"),
        )
        for name, rows, expected in cases:
            counts = study.counters(["test"])
            study._checks(counts, "test", (job.current, rows), job.current, job.current + job.following)
            self.assertEqual(counts["test"][expected], 1, name)
        self.assertEqual(replace(job, following=()).current, job.current)

    def test_archive_and_benchmark_selection(self):
        s = Sample()
        plan = study.visits(s)
        self.assertEqual((len(plan), sum(bool(x.following) for x in plan)), (181, 5))
        micro = measure.fixed_plan(s)
        self.assertEqual(
            (len(micro), len({x.buyer for x in micro}), sum(len(x.bills) for x in micro)), (20, 15, 205)
        )
        study.validate(load(study.ROOT / "results.json"))
        fields.validate_comparison(load(study.ROOT / "fields.json"))
        measure.validate_timing(load(study.ROOT / "timing.json"))
        fields.validate_timing(load(study.ROOT / "field_timing.json"))

    def test_prevent_stale_page_scores_and_costs(self):
        for filename, check, path in (
            ("results.json", study.validate, ("policies", "next_required", "pass")),
            ("results.json", study.validate, ("native", "selects")),
            ("results.json", study.validate, ("second_page", "requests")),
            ("fields.json", fields.validate_comparison, ("methods", "lean", "detail_cells")),
            (
                "fields.json",
                fields.validate_comparison,
                ("methods", "batched", "checks", "columns", "fail"),
            ),
            ("field_timing.json", fields.validate_timing, ("samples_ns", "lean", 0)),
            ("field_timing.json", fields.validate_timing, ("delta_ns", "batched", "min")),
            ("timing.json", measure.validate_timing, ("summary", "median_ns", "checked")),
            ("timing.json", measure.validate_timing, ("code", "contents.py", "physical")),
        ):
            data = load(study.ROOT / filename)
            obj = data
            for key in path[:-1]:
                obj = obj[key]
            obj[path[-1]] = -1
            with self.subTest(path=path), self.assertRaises(ValueError):
                check(data)

    def test_field_gate_can_fail_while_all_orders_match(self):
        methods = load(study.ROOT / "fields.json")["methods"]
        for method in ("original", "batched", "lean"):
            doc = fields.receipt(method, methods[method])
            self.assertEqual(doc["verdict"], "pass" if method == "lean" else "fail")
            self.assertEqual(doc["totals"]["checks"]["orders"]["pass"], 181)
            self.assertEqual(doc["pages"], 181)
        broken = methods["lean"]
        broken["checks"]["columns"]["pass"] -= 1
        with self.assertRaises(ValueError):
            fields.receipt("lean", broken)
        broken["checks"]["columns"]["review"] += 1
        self.assertEqual(fields.receipt("lean", broken)["verdict"], "review")

    def test_field_gate_rejects_different_method_and_edited_results(self):
        methods = load(study.ROOT / "fields.json")["methods"]
        report = fields.receipt("lean", methods["lean"])
        with TemporaryDirectory() as root:
            path = Path(root) / "check.json"
            path.write_bytes(canonical(report))
            fields.verify_file(path, report)
            with self.assertRaises(ValueError):
                fields.verify_file(path, fields.receipt("original", methods["original"]))
            for invalid in (
                canonical({**report, "verdict": "fail"}),
                canonical({**report, "extra": 1}),
                b"{}",
                b" " * 65537,
            ):
                path.write_bytes(invalid)
                with self.assertRaises(ValueError):
                    fields.verify_file(path, report)
