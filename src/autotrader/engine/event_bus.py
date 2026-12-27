"""Bounded in-process event bus with explicit backpressure."""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import suppress

from autotrader.engine.events import EventEnvelope


class EventBus:
    """A single-process queue; publish waits when consumers cannot keep up."""

    def __init__(self, *, maxsize: int = 10_000) -> None:
        if maxsize < 1:
            raise ValueError("maxsize must be positive")
        self._queue: asyncio.Queue[EventEnvelope] = asyncio.Queue(maxsize=maxsize)
        self._closed = False
        self._closed_event = asyncio.Event()

    async def publish(self, event: EventEnvelope) -> None:
        if self._closed:
            raise RuntimeError("event bus is closed")
        put_task = asyncio.create_task(self._queue.put(event))
        closed_task = asyncio.create_task(self._closed_event.wait())
        try:
            done, _ = await asyncio.wait(
                (put_task, closed_task), return_when=asyncio.FIRST_COMPLETED
            )
            if put_task in done:
                await put_task
                return

            # Closing the bus must release producers blocked by backpressure.
            put_task.cancel()
            try:
                await put_task
            except asyncio.CancelledError:
                raise RuntimeError("event bus is closed") from None
            # The queue accepted the event concurrently with close().
        finally:
            for task in (put_task, closed_task):
                if not task.done():
                    task.cancel()
            await asyncio.gather(put_task, closed_task, return_exceptions=True)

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
        self._closed_event.set()

