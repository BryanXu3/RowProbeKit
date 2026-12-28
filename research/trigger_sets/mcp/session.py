"""A narrow cancellation wrapper for dedicated, read-only asyncio tasks."""

import asyncio
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import TypeVar

T = TypeVar("T")
SessionFactory = Callable[[], AbstractAsyncContextManager[T]]


def close_before_cancel(connect: SessionFactory[T]) -> SessionFactory[T]:
    """Defer a single delivered cancellation until after normal session exit.

    Use only when the caller owns the task and successful exit has no
    transaction semantics. Repeated cancellation and cleanup failures
    propagate. Entry and shutdown are outside the protected region.
    """

    @asynccontextmanager
    async def open_session():
        cancelled = None
        async with connect() as call:
            try:
                yield call
            except asyncio.CancelledError as exc:
                # This experiment owns the search task. Handle exactly one delivered cancellation.
                task = asyncio.current_task()
                if task is None or task.cancelling() != 1:
                    raise
                task.uncancel()
                cancelled = exc
        if cancelled is not None:
            raise cancelled

    return open_session
