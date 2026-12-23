"""Capture from an application-owned, resettable, read-only fixture.

The caller owns the tool. This module never spawns binaries or contacts a server.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Iterator
from copy import deepcopy

from .spec import (
    ATTEMPTS,
    CAPTURE,
    LIMIT,
    InputError,
    Obj,
    canonical,
    freeze,
    index_run,
    require,
    valid_id,
    validate,
    validate_observation,
    worlds,
)

Handler = Callable[[str, str, str, Obj], Obj]
AsyncHandler = Callable[[str, str, str, Obj], Awaitable[Obj]]


def ok(data: Obj, sources: list[str] | None = None) -> Obj:
    """Only pass observed source tokens from independent instrumentation."""
    result = {"status": "ok", "data": data}
    if sources is not None:
        result["sources"] = sources
    return result


def denied(sources: list[str] | None = None) -> Obj:
    """An explicit refusal with no payload. Never use for errors or timeouts.

    Only on an expect_no_rows probe, provide the business row keys independently
    recorded before refusal. An observed empty list differs from no observer.
    """
    return {"status": "denied", **({"sources": sources} if sources is not None else {})}


def unavailable() -> Obj:
    """No reliable observation, for example an upstream timeout."""
    return {"status": "unavailable"}


class _Recorder:
    def __init__(self, contract: Obj, build: str):
        self.digest = validate(contract)
        self.spec = json.loads(freeze(contract))
        require(valid_id(build), "Invalid build identifier")
        self.build = build
        self.events: list[Obj] = []
        self.size = 0

    def schedule(self) -> Iterator[tuple[Obj, tuple[str, str, str, Obj]]]:
        # Run a second pass over the whole suite to help surface leaked state.
        for attempt in ATTEMPTS:
            for case in self.spec["cases"]:
                for probe in worlds(case):
                    head = {"case": case["id"], "probe": probe["id"], "attempt": attempt}
                    yield head, (case["id"], probe["id"], case["tool"], deepcopy(case["args"]))

    def location(self, header: Obj) -> str:
        return f"{self.build} / {header['case']} / {header['probe']} / attempt {header['attempt']}"

    def record(self, header: Obj, value: Obj) -> None:
        try:
            validate_observation(value)
            raw = canonical({**header, "result": value})
        except InputError as error:
            raise InputError(f"{self.location(header)}: {error}") from None
        self.size += len(raw)
        require(self.size <= LIMIT, "Capture exceeds 8 MiB")
        # Freeze mutable results before the next call can modify them.
        self.events.append(json.loads(raw))

    def finish(self) -> Obj:
        run = {
            "format": CAPTURE,
            "contract_sha256": self.digest,
            "build": self.build,
            "events": self.events,
        }
        index_run(self.spec, self.digest, run)
        return run


def capture(contract: Obj, build: str, handler: Handler) -> Obj:
    """Run each context twice. Return a local capture, which contains raw data."""
    recorder = _Recorder(contract, build)
    for header, args in recorder.schedule():
        try:
            value = handler(*args)
        except Exception:  # noqa: BLE001 - do not display arbitrary handler text
            raise InputError(
                f"{recorder.location(header)}: fixture handler failed. Inspect the fixture locally"
            ) from None
        recorder.record(header, value)
    return recorder.finish()


async def capture_async(contract: Obj, build: str, handler: AsyncHandler) -> Obj:
    """Async handlers run sequentially to avoid confusing fixture state changes."""
    recorder = _Recorder(contract, build)
    for header, args in recorder.schedule():
        try:
            value = await handler(*args)
        except Exception:  # noqa: BLE001 - do not display arbitrary handler text
            raise InputError(
                f"{recorder.location(header)}: async fixture handler failed. Inspect the fixture locally"
            ) from None
        recorder.record(header, value)
    return recorder.finish()
