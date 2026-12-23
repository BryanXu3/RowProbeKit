"""Compare two local lookup factories with cold controls and warm sequences.

Each factory creates a new isolated instance, optionally as a context manager.
The harness owns the call order. The application owns isolation and instrumentation.
"""

from __future__ import annotations

import hashlib
import inspect
import json
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager, AbstractContextManager, AsyncExitStack, ExitStack
from typing import Any

from .history_report import RunIndex, _replies, build_report
from .history_spec import LOG, MAX_PLAN_BYTES, PathIds, observation, schedule
from .record import denied, unavailable
from .spec import (
    ATTEMPTS,
    LIMIT,
    InputError,
    Obj,
    canonical,
    freeze,
    keys,
    require,
    valid_id,
)
from .sqlite_handler import LookupRefused, LookupUnavailable

Factory = Callable[[], Any]


def _identifiers(before: str, after: str, outputs_only: bool) -> None:
    require(
        valid_id(before) and valid_id(after) and before != after, "Expected two distinct public build ids"
    )
    require(type(outputs_only) is bool, "Invalid reply-only flag")


async def _resolve(value: Any) -> Any:
    return await value if inspect.isawaitable(value) else value


class _Log:
    def __init__(self, digest: str, build: str):
        require(valid_id(build), "Invalid public build id")
        self.data = {"format": LOG, "plan_sha256": digest, "build": build, "runs": []}
        self._budget = LIMIT - len(canonical(self.data))

    def sync(self, value: Any) -> Any:
        if inspect.isawaitable(value) or (
            isinstance(value, AbstractAsyncContextManager)
            and not isinstance(value, AbstractContextManager)
            and not callable(value)
        ):
            self.hint = "use capture_async or compare_async for async adapters"
            if inspect.iscoroutine(value):
                value.close()
            raise InputError(self.hint)
        return value

    def start(self, path: PathIds, attempt: int) -> None:
        self.hint = "check the factory and session setup"
        self._results: list[Obj] = []
        run = {"path": list(path), "attempt": attempt, "results": self._results}
        self._budget -= len(canonical(run)) + int(bool(self.data["runs"]))
        require(self._budget >= 0, "History log exceeds 8 MiB")
        self.data["runs"].append(run)

    def add(self, result: Obj) -> bool:
        self.hint = "check ok, denied or unavailable and JSON types (encode decimals as strings)"
        observation(result)
        encoded = freeze(result)
        self.hint = "reduce the log size to at most 8 MiB"
        self._budget -= len(encoded) + int(bool(self._results))
        require(self._budget >= 0, "History log exceeds 8 MiB")
        self._results.append(json.loads(encoded))
        return result["status"] != "unavailable"


class HistoryTrial:
    """A frozen, finite schedule for stateless business expectations on stateful tools.

    Raw captures are private. Share only redacted reports with public aliases.
    """

    def __init__(self, plan: Obj):
        encoded = freeze(plan)
        require(len(encoded) <= MAX_PLAN_BYTES, "History plan exceeds 256 KiB")
        self._plan = json.loads(encoded)
        self._paths = schedule(self._plan)
        self._digest = hashlib.sha256(canonical(self._plan)).hexdigest()
        self._requests = {step["id"]: freeze(step["request"]) for step in self._plan["steps"]}

    @property
    def plan(self) -> Obj:
        return json.loads(freeze(self._plan))

    @property
    def digest(self) -> str:
        return self._digest

    @property
    def paths(self) -> tuple[PathIds, ...]:
        return self._paths

    @property
    def calls_per_pass(self) -> int:
        return sum(map(len, self.paths))

    def capture(self, build: str, factory: Factory) -> Obj:
        """Run both passes. Only a returned unavailable, TimeoutError or LookupUnavailable stops a path."""
        log = _Log(self.digest, build)
        for attempt in ATTEMPTS:
            for i, path in enumerate(self.paths, start=1):
                log.start(path, attempt)
                position = 0
                complete = False
                try:
                    with ExitStack() as stack:
                        handler = log.sync(factory())
                        if isinstance(handler, AbstractContextManager):
                            handler = log.sync(stack.enter_context(handler))
                        for alias in path:
                            position += 1
                            log.hint = (
                                "check the application handler"
                                if callable(handler)
                                else "the factory must return a callable handler"
                            )
                            try:
                                result = log.sync(handler(json.loads(self._requests[alias])))
                            except LookupRefused:
                                result = denied()
                            except (TimeoutError, LookupUnavailable):
                                result = unavailable()
                            if not log.add(result):
                                break
                        log.hint = "check session cleanup"
                        complete = True
                except Exception:  # noqa: BLE001 - hide application errors, including private InputError text
                    complete = False
                if not complete:
                    raise InputError(
                        f"History capture aborted at pass {attempt}, path {i}, step {position}. {log.hint}"
                    )
        canonical(log.data)
        return log.data

    async def capture_async(self, build: str, factory: Factory) -> Obj:
        """Await each call before the next. Close one session before starting another."""
        log = _Log(self.digest, build)
        for attempt in ATTEMPTS:
            for i, path in enumerate(self.paths, start=1):
                log.start(path, attempt)
                position = 0
                complete = False
                interruption = None
                try:
                    async with AsyncExitStack() as stack:
                        handler = await _resolve(factory())
                        if isinstance(handler, AbstractAsyncContextManager):
                            handler = await stack.enter_async_context(handler)
                        elif isinstance(handler, AbstractContextManager):
                            handler = stack.enter_context(handler)
                        try:
                            for alias in path:
                                position += 1
                                log.hint = (
                                    "check the application handler"
                                    if callable(handler)
                                    else "the factory must return a callable handler"
                                )
                                try:
                                    result = await _resolve(handler(json.loads(self._requests[alias])))
                                except LookupRefused:
                                    result = denied()
                                except (TimeoutError, LookupUnavailable):
                                    result = unavailable()
                                if not log.add(result):
                                    break
                        except BaseException as exc:
                            # A context manager may suppress cancellation. Never continue that trial.
                            if not isinstance(exc, Exception):
                                interruption = exc
                            raise
                        log.hint = "check session cleanup"
                        complete = True
                except Exception:  # noqa: BLE001 - application errors can contain private information
                    complete = False
                if interruption is not None:
                    raise interruption
                if not complete:
                    raise InputError(
                        f"History capture aborted at pass {attempt}, path {i}, step {position}. {log.hint}"
                    )
        canonical(log.data)
        return log.data

    def _index(self, capture: Obj) -> RunIndex:
        canonical(capture)
        keys(capture, {"format", "plan_sha256", "build", "runs"})
        require(capture["format"] == LOG and capture["plan_sha256"] == self.digest, "History plan mismatch")
        require(valid_id(capture["build"]) and type(capture["runs"]) is list, "Invalid history capture")
        expected = set(self.paths)
        index: RunIndex = {}
        for run in capture["runs"]:
            keys(run, {"path", "attempt", "results"})
            path, attempt, events = run["path"], run["attempt"], run["results"]
            require(type(path) is list and all(valid_id(x) for x in path), "Invalid run path")
            require(
                tuple(path) in expected and type(attempt) is int and attempt in ATTEMPTS, "Unexpected run"
            )
            key = tuple(path), attempt
            require(key not in index, "Duplicate history run")
            require(type(events) is list and len(events) <= len(path), "Invalid number of recorded calls")
            for i, event in enumerate(events):
                observation(event)
                require(
                    event["status"] != "unavailable" or i == len(events) - 1,
                    "Calls recorded after interruption",
                )
            index[key] = events
        return index

    def assess(self, reference: Obj, candidate: Obj, *, outputs_only: bool = False) -> Obj:
        """Replay a private pair. Missing runs and truncated tails are evidence gaps."""
        captures = self._index(reference), self._index(candidate)
        names = reference["build"], candidate["build"]
        _identifiers(*names, outputs_only)
        return build_report(self._plan, self.digest, self.paths, names, captures, outputs_only)

    def assess_both(self, reference: Obj, candidate: Obj) -> dict[str, Obj]:
        """Score the same two captures once. Return independent full and reply-only receipts."""
        full = self.assess(reference, candidate)
        return {"full": full, "reply": _replies(full)}

    def compare(
        self,
        reference: Factory,
        candidate: Factory,
        *,
        before: str = "reference",
        after: str = "candidate",
        outputs_only: bool = False,
    ) -> Obj:
        _identifiers(before, after, outputs_only)
        return self.assess(
            self.capture(before, reference), self.capture(after, candidate), outputs_only=outputs_only
        )

    async def compare_async(
        self,
        reference: Factory,
        candidate: Factory,
        *,
        before: str = "reference",
        after: str = "candidate",
        outputs_only: bool = False,
    ) -> Obj:
        _identifiers(before, after, outputs_only)
        return self.assess(
            await self.capture_async(before, reference),
            await self.capture_async(after, candidate),
            outputs_only=outputs_only,
        )
