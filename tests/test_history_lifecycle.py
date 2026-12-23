"""Exercise public history APIs with local, synthetic lookups and per-path state."""

import asyncio
import traceback
import unittest
from contextlib import asynccontextmanager, contextmanager, suppress
from copy import deepcopy
from functools import partial

from rowprobekit import InputError, LookupRefused, LookupUnavailable, denied, ok, unavailable
from rowprobekit.history import HistoryTrial

PATHS = ("a", "b", "aba", "aaa") * 2


def plan():
    return {
        "format": "rowprobekit/history-plan-v1",
        "name": "public",
        "steps": [
            {
                "id": "a",
                "request": {"key": "a", "labels": ["private-request"]},
                "expect": {"items": ["private-value"]},
                "sources": ["k"],
            },
            {"id": "b", "request": {"key": "b", "labels": ["private-request"]}, "deny": True},
        ],
        "paths": [["a", "b", "a"], ["a", "a", "a"]],
    }


def lookup(request):
    if request["key"] == "b":
        return denied()
    return ok({"items": ["private-value"]}, ["k"])


def reference():
    return lookup


def timeline(paths):
    return [event for path in paths for event in ("open", *path, "close")]


@contextmanager
def managed(events, handler):
    def read(request):
        events.append(request["key"])
        return handler(request)

    events.append("open")
    try:
        yield read
    finally:
        events.append("close")


def async_reader(handler):
    async def read(request):
        await asyncio.sleep(0)
        return handler(request)

    return read


@asynccontextmanager
async def async_managed(events, handler):
    with managed(events, handler) as read:
        try:
            yield async_reader(read)
        finally:
            await asyncio.sleep(0)


class HistoryLifecycleTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.trial = HistoryTrial(plan())

    @contextmanager
    def redacted_error(self):
        with self.assertRaises(InputError) as caught:
            yield
        self.assertNotIn("private-", "".join(traceback.format_exception(caught.exception)))

    async def test_adapter_diagnostics_do_not_include_application_data(self):
        async def async_reader(request):
            return lookup(request)

        def interrupted(_request):
            raise InputError("private-application-message")

        for factory, hint in (
            (lambda: async_reader, "capture_async"),
            (lambda: lambda _: ok({"private-field": 5.5}), "JSON types"),
            (lambda: interrupted, "application handler"),
            (lambda: None, "callable handler"),
        ):
            with self.subTest(hint=hint), self.assertRaisesRegex(InputError, hint) as error:
                self.trial.capture("reader", factory)
            self.assertNotIn("private-", "".join(traceback.format_exception(error.exception)))
        with self.assertRaisesRegex(InputError, "application handler") as error:
            await self.trial.capture_async("reader", lambda: interrupted)
        self.assertNotIn("private-", "".join(traceback.format_exception(error.exception)))

    def test_state_lasts_one_path_and_exposes_a_third_read_fault(self):
        sessions = []

        def factory():
            calls = []
            sessions.append(calls)

            def read(request):
                calls.append(request["key"])
                if calls == ["a", "a", "a"]:
                    return denied()
                return lookup(request)

            return read

        report = self.trial.compare(reference, factory)
        self.assertEqual(["".join(path) for path in sessions], list(PATHS))
        self.assertEqual(report["verdict"], "fail")

    def test_nested_requests_and_saved_responses_are_independent(self):
        source = plan()
        original = deepcopy(source)
        trial = HistoryTrial(source)
        expected = trial.capture("test", reference)
        seen, replies = [], []

        def read(request):
            seen.append(request["labels"].copy())
            request["labels"].clear()
            # A service may reuse its result buffers as soon as the next call begins.
            if replies:
                replies[-1]["data"]["items"].clear()
                replies[-1]["sources"].clear()
            result = lookup(request)
            if "data" in result:
                replies.append(result)
            return result

        actual = trial.capture("test", lambda: read)
        replies[-1].clear()
        self.assertEqual(actual, expected)
        self.assertEqual(source, original)
        self.assertEqual(seen, [["private-request"]] * sum(map(len, PATHS)))

    def test_refusal_is_an_observation_and_keeps_the_session_open(self):
        events = []

        def refuse(request):
            if request["key"] == "b":
                raise LookupRefused("private-reason")
            return lookup(request)

        actual = self.trial.capture("test", partial(managed, events, refuse))
        self.assertEqual(events, timeline(PATHS))
        self.assertEqual(actual, self.trial.capture("test", reference))

    async def test_unavailable_stops_only_the_current_path_and_still_closes_it(self):
        expected = timeline(("a", "b", "ab", "aaa") * 2)
        for signal in (TimeoutError, LookupUnavailable, None):

            def missing(request, error=signal):
                if request["key"] != "b":
                    return lookup(request)
                if error is None:
                    return unavailable()
                raise error("private-timeout")

            with self.subTest(signal=signal):
                events = []
                report = self.trial.compare(reference, partial(managed, events, missing))
                self.assertEqual(report["verdict"], "review")
                self.assertEqual(events, expected)
                self.assertNotIn("private-", str(report))
                events.clear()
                native = await self.trial.compare_async(
                    partial(async_reader, lookup), partial(async_managed, events, missing)
                )
                self.assertEqual(native, report)
                self.assertEqual(events, expected)

    async def test_native_factories_and_sync_context_produce_identical_captures(self):
        async def factory():
            await asyncio.sleep(0)
            return async_reader(lookup)

        @contextmanager
        def sync_context():
            with managed(events, lookup) as read:
                yield async_reader(read)

        expected = self.trial.capture("test", reference)
        for make in (partial(async_reader, lookup), factory):
            self.assertEqual(await self.trial.capture_async("test", make), expected)
        events = []
        for make in (sync_context, partial(async_managed, events, lookup)):
            events.clear()
            self.assertEqual(await self.trial.capture_async("test", make), expected)
            self.assertEqual(events, timeline(PATHS))

    async def test_async_calls_do_not_overlap_across_awaits(self):
        events = []

        @asynccontextmanager
        async def service():
            async def read(request):
                key = request["key"]
                events.append(key)
                await asyncio.sleep(0)
                events.append(key.upper())
                if key == "b":
                    raise LookupRefused("private-reason")
                return lookup(request)

            events.append("open")
            try:
                yield read
            finally:
                await asyncio.sleep(0)
                events.append("close")

        report = await self.trial.compare_async(partial(async_reader, lookup), service)
        self.assertEqual(report["verdict"], "pass")
        self.assertEqual(events, timeline(("aA", "bB", "aAbBaA", "aAaAaA") * 2))
        self.assertEqual(report, self.trial.compare(reference, reference))

    async def test_handler_faults_and_invalid_observations_close_before_propagating(self):
        def crash(request):
            raise RuntimeError(f"private-fault {request}")

        def malformed(request):
            return {"status": "private-invalid", "data": request}

        def application_error(request):
            raise InputError(f"private-application-error {request}")

        for handler in (crash, malformed, application_error):
            with self.subTest(handler=handler):
                events = []
                with self.redacted_error():
                    self.trial.capture("test", partial(managed, events, handler))
                self.assertEqual(events, ["open", "a", "close"])
                events.clear()
                with self.redacted_error():
                    await self.trial.capture_async("test", partial(async_managed, events, handler))
                self.assertEqual(events, ["open", "a", "close"])

    async def test_suppressed_handler_error_still_aborts_the_capture(self):
        events = []

        def crash(request):
            raise RuntimeError(f"private-failure {request}")

        @contextmanager
        def silent():
            with managed(events, crash) as read, suppress(RuntimeError):
                yield read
            events.append("suppressed")

        @asynccontextmanager
        async def silent_async():
            async with async_managed(events, crash) as read:
                with suppress(RuntimeError):
                    yield read
            events.append("suppressed")

        with self.redacted_error():
            self.trial.capture("test", silent)
        self.assertEqual(events, ["open", "a", "close", "suppressed"])
        events.clear()
        with self.redacted_error():
            await self.trial.capture_async("test", silent_async)
        self.assertEqual(events, ["open", "a", "close", "suppressed"])

    async def test_factory_errors_do_not_escape_as_application_exceptions(self):
        def broken():
            raise ValueError("private-factory")

        async def broken_async():
            await asyncio.sleep(0)
            raise RuntimeError("private-async-factory")

        with self.redacted_error():
            self.trial.capture("test", broken)
        with self.redacted_error():
            await self.trial.capture_async("test", broken_async)

    async def test_teardown_error_aborts_without_starting_another_path(self):
        events = []

        @contextmanager
        def broken():
            with managed(events, lookup) as read:
                yield read
            raise ValueError("private-close")

        @asynccontextmanager
        async def broken_async():
            async with async_managed(events, lookup) as read:
                yield read
            raise ValueError("private-async-close")

        with self.redacted_error():
            self.trial.capture("test", broken)
        self.assertEqual(events, ["open", "a", "close"])
        events.clear()
        with self.redacted_error():
            await self.trial.capture_async("test", broken_async)
        self.assertEqual(events, ["open", "a", "close"])

    async def test_cancellation_during_a_warm_call_awaits_cleanup_and_propagates(self):
        closed = []

        @asynccontextmanager
        async def service():
            calls = []

            async def read(request):
                calls.append(request["key"])
                if calls == ["a", "b"]:
                    asyncio.current_task().cancel()
                    await asyncio.sleep(0)
                return lookup(request)

            try:
                yield read
            finally:
                await asyncio.sleep(0)
                closed.append("".join(calls))

        task = asyncio.create_task(self.trial.capture_async("test", service))
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(task.cancelled())
        self.assertEqual(closed, ["a", "b", "ab"])

    async def test_sync_and_async_contexts_cannot_swallow_task_cancellation(self):
        async def read(request):
            events.append(request["key"])
            asyncio.current_task().cancel()
            await asyncio.sleep(0)
            return lookup(request)

        @contextmanager
        def silent():
            with suppress(asyncio.CancelledError):
                yield read
            events.append("suppressed")

        @asynccontextmanager
        async def silent_async():
            with suppress(asyncio.CancelledError):
                yield read
            await asyncio.sleep(0)
            events.append("suppressed")

        for make in (silent, silent_async):
            with self.subTest(factory=make):
                events = []
                task = asyncio.create_task(self.trial.capture_async("test", make))
                with self.assertRaises(asyncio.CancelledError):
                    await task
                self.assertTrue(task.cancelled())
                self.assertEqual(events, ["a", "suppressed"])
