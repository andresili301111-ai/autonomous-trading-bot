"""Bounded in-process event bus with explicit backpressure."""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from autotrader.engine.events import EventEnvelope


class EventBus:
    """A single-process queue; publish waits when consumers cannot keep up."""

    def __init__(self, *, maxsize: int = 10_000) -> None:
        if maxsize < 1:
            raise ValueError("maxsize must be positive")
        self._queue: asyncio.Queue[EventEnvelope] = asyncio.Queue(maxsize=maxsize)
        self._closed = False

    async def publish(self, event: EventEnvelope) -> None:
        if self._closed:
            raise RuntimeError("event bus is closed")
        await self._queue.put(event)

    async def consume(self) -> AsyncIterator[EventEnvelope]:
        while not self._closed or not self._queue.empty():
            try:
                event = await asyncio.wait_for(self._queue.get(), timeout=0.25)
            except asyncio.TimeoutError:
                continue
            try:
                yield event
            finally:
                self._queue.task_done()

    async def join(self) -> None:
        await self._queue.join()

    def close(self) -> None:
        self._closed = True

