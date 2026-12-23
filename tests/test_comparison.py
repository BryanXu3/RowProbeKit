"""Public capture and comparison behavior for a synthetic stock lookup."""

import asyncio
import unittest

from rowprobekit import InputError, capture, capture_async, compare, denied, ok, unavailable

STOCK = {"units": 1, "open": True, "bins": ["A", "B"]}


def contract(*sites):
    return {
        "format": "rowprobekit/v1",
        "name": "inventory",
        "cases": [
            {
                "id": site,
                "tool": "stock",
                "args": {"route": {"sites": [site]}},
                "expect": STOCK,
                "probes": [
                    {"id": "other", "kind": "invariant"},
                    {"id": "restock", "kind": "responsive", "expect": {**STOCK, "units": 2}},
                    {"id": "closed", "kind": "deny"},
                ],
            }
            for site in sites
        ],
    }


def lookup(_site, probe, _tool, _args):
    if probe == "closed":
        return denied()
    return ok({**STOCK, "units": 2 if probe == "restock" else 1})


def record(spec, build, overrides):
    def observe(site, probe, tool, args):
        if (site, probe) in overrides:
            return overrides[site, probe]
        return lookup(site, probe, tool, args)

    return capture(spec, build, observe)


class CaptureTests(unittest.IsolatedAsyncioTestCase):
    def test_two_full_passes_with_fresh_arguments_and_frozen_results(self):
        spec = contract("west", "east")
        calls = []
        shared = {"history": []}

        def mutate(site, probe, tool, args):
            sites = args["route"]["sites"]
            calls.append((site, probe, tool, tuple(sites)))
            sites.clear()
            shared["history"].append(probe)
            return ok(shared)

        run = capture(spec, "old", mutate)
        shared["history"].clear()
        schedule = [
            (site, probe, "stock", (site,))
            for site in ("west", "east")
            for probe in ("base", "other", "restock", "closed")
        ]
        self.assertEqual(calls, schedule * 2)
        self.assertEqual(spec["cases"][0]["args"], {"route": {"sites": ["west"]}})
        self.assertEqual([e["attempt"] for e in run["events"]], [1] * 8 + [2] * 8)
        for n, event in enumerate(run["events"], 1):
            self.assertEqual(event["result"]["data"]["history"], [c[1] for c in calls[:n]])

    async def test_async_calls_run_sequentially_and_match_sync_capture(self):
        spec = contract("west", "east")
        timeline = []

        async def observe(*args):
            timeline.append("start")
            await asyncio.sleep(0)
            timeline.append("end")
            return lookup(*args)

        run = await capture_async(spec, "new", observe)
        self.assertEqual(run, capture(spec, "new", lookup))
        self.assertEqual(timeline, ["start", "end"] * 16)

    async def test_fixture_errors_hide_details_and_cancellation_propagates(self):
        spec = contract("west")

        def broken(*_args):
            raise RuntimeError("SyntheticPrivateValue")

        async def async_broken(*args):
            return broken(*args)

        async def cancelled(*_args):
            raise asyncio.CancelledError

        with self.assertRaises(InputError) as sync_error:
            capture(spec, "old", broken)
        with self.assertRaises(InputError) as async_error:
            await capture_async(spec, "new", async_broken)
        for error in (sync_error, async_error):
            self.assertNotIn("SyntheticPrivateValue", str(error.exception))
        with self.assertRaises(asyncio.CancelledError):
            await capture_async(spec, "new", cancelled)

    def test_denials_cannot_carry_business_data_or_sources(self):
        for part in ({"data": STOCK}, {"sources": ["west"]}):
            with self.subTest(part=part), self.assertRaises(InputError):
                record(contract("west"), "new", {("west", "closed"): {**denied(), **part}})


class ComparisonTests(unittest.TestCase):
    def test_repeated_field_and_type_changes(self):
        spec = contract("west")
        old = capture(spec, "old", lookup)
        for result, expected in (
            (ok(dict(reversed(STOCK.items()))), None),
            (ok({**STOCK, "units": True}), "VALUE_MISMATCH"),
            (ok({**STOCK, "open": 1}), "VALUE_MISMATCH"),
            (ok({**STOCK, "bins": ["B", "A"]}), "VALUE_MISMATCH"),
            (ok({"units": 1, "open": True}), "MISSING_FIELDS"),
            (ok({**STOCK, "note": "extra"}), "EXTRA_FIELDS"),
            (denied(), "UNEXPECTED_DENIAL"),
        ):
            with self.subTest(result=result):
                new = record(spec, "new", {("west", "base"): result})
                report = compare(spec, old, new)
                self.assertEqual(report["verdict"], "fail" if expected else "pass")
                findings = report["cases"][0]["after"]["findings"]
                self.assertEqual(findings, [{"probe": "base", "code": expected}] if expected else [])

    def test_required_denial_is_distinct_from_empty_output_or_absent_calls(self):
        spec = contract("west")
        old = capture(spec, "old", lookup)
        for result, gate, delta in (
            (denied(), "pass", "same"),
            (ok({}), "fail", "changed"),
            (unavailable(), "review", "unknown"),
            (None, "review", "unknown"),
        ):
            with self.subTest(result=result):
                override = {} if result is None else {("west", "closed"): result}
                new = record(spec, "new", override)
                if result is None:
                    new["events"] = [e for e in new["events"] if e["probe"] != "closed"]
                report = compare(spec, old, new)
                self.assertEqual(report["verdict"], gate)
                self.assertEqual(report["cases"][0]["output_delta"]["closed"], delta)

    def test_all_build_transitions_follow_the_contract_even_if_answers_match(self):
        spec = contract("west")
        good, bad, unknown = ok(STOCK), ok({**STOCK, "units": 9}), unavailable()
        for left, right, transition, gate in (
            (good, good, "stable", "pass"),
            (good, bad, "regression", "fail"),
            (bad, good, "fixed", "pass"),
            (bad, bad, "persistent", "fail"),
            (good, unknown, "unresolved", "review"),
            (bad, unknown, "unresolved", "review"),
            (unknown, good, "unresolved", "review"),
            (unknown, bad, "unresolved", "fail"),
            (unknown, unknown, "unresolved", "review"),
        ):
            with self.subTest(left=left, right=right):
                old = record(spec, "old", {("west", "base"): left})
                new = record(spec, "new", {("west", "base"): right})
                report = compare(spec, old, new)
                case = report["cases"][0]
                self.assertEqual(
                    (case["transition"], case["gate"], report["verdict"]), (transition, gate, gate)
                )
                if transition == "persistent":
                    self.assertEqual(case["output_delta"]["base"], "same")

    def test_aggregate_gate_and_counts_ignore_event_order(self):
        spec = contract("west", "east", "south")
        old = capture(spec, "old", lookup)
        updates = {("east", "base"): unavailable()}
        self.assertEqual(compare(spec, old, record(spec, "new", updates))["verdict"], "review")
        updates["south", "closed"] = ok(STOCK)
        new = record(spec, "new", updates)
        report = compare(spec, old, new)
        self.assertEqual(report["verdict"], "fail")
        self.assertEqual([c["gate"] for c in report["cases"]], ["pass", "review", "fail"])
        summary = report["summary"]
        self.assertEqual(summary["candidate"], {"pass": 1, "review": 1, "fail": 1})
        self.assertEqual(
            summary["transitions"],
            {"stable": 1, "regression": 1, "fixed": 0, "persistent": 0, "unresolved": 1},
        )
        for key in ("baseline_calls", "candidate_calls", "expected_calls_per_build"):
            self.assertEqual(summary[key], 24)
        old["events"].reverse()
        new["events"].sort(key=lambda e: (e["probe"], e["attempt"]))
        self.assertEqual(compare(spec, old, new), report)
