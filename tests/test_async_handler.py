"""Run actual sqlite3 handlers across awaits without depending on MCP."""

import asyncio
import json
import sqlite3
import unittest

from rowprobekit import InputError, LookupUnavailable, QueryExample
from rowprobekit.query import pickup_fixture


class AsyncHandlerTests(unittest.IsolatedAsyncioTestCase):
    async def test_same_as_synchronous_with_ordered_isolated_connections(self):
        example = QueryExample(pickup_fixture(), presence=True)
        databases = []

        def wrap(handler):
            async def call(db, request):
                if databases:
                    with self.assertRaises(sqlite3.ProgrammingError):
                        databases[-1].execute("SELECT 1")
                databases.append(db)
                await asyncio.sleep(0)
                return handler(db, request)

            return call

        result = await example.trial.compare_async(wrap(example.reference), wrap(example.candidate))
        self.assertEqual(result, example.compare())
        self.assertEqual(len(set(databases)), 48)
        with self.assertRaises(sqlite3.ProgrammingError):
            databases[-1].execute("SELECT 1")

    async def test_no_answer_is_not_a_refusal_and_does_not_erase_reads(self):
        example = QueryExample(pickup_fixture())

        async def lost(db, request):
            await asyncio.sleep(0)
            raise LookupUnavailable("private-response")

        async def late(db, request):
            db.execute("SELECT row_key FROM records").fetchall()
            await asyncio.sleep(0)
            raise LookupUnavailable("private-response")

        missing = await example.trial.compare_async(self._async(example.reference), lost)
        self.assertEqual(missing["verdict"], "review")
        observed = await example.trial.compare_async(self._async(example.reference), late)
        self.assertEqual(observed["verdict"], "fail")
        for report, count in ((missing, 0), (observed, 5)):
            self.assertNotIn("private-response", json.dumps(report))
            refusal = report["cases"][0]["after"]["worlds"][-1]
            self.assertEqual(refusal["kind"], "deny")
            self.assertIn("UNAVAILABLE", refusal["codes"])
            self.assertEqual([x["count"] for x in refusal["fetches"]], [count] * 2)

    @staticmethod
    def _async(handler):
        async def run(db, request):
            return handler(db, request)

        return run

    async def test_cancellation_closes_database_and_is_not_scored(self):
        example = QueryExample(pickup_fixture())
        seen = []

        async def cancel(db, request):
            seen.append(db)
            raise asyncio.CancelledError()

        with self.assertRaises(asyncio.CancelledError):
            await example.trial.capture_async("async", cancel)
        self.assertEqual(len(seen), 1)
        with self.assertRaises(sqlite3.ProgrammingError):
            seen[0].execute("SELECT 1")

    async def test_programming_error_does_not_disclose_private_details(self):
        async def crash(db, request):
            raise ValueError("private-error")

        trial = QueryExample(pickup_fixture()).trial
        with self.assertRaises(InputError) as caught:
            await trial.capture_async("async", crash)
        self.assertNotIn("private-error", str(caught.exception))
        self.assertIn("base", str(caught.exception))
