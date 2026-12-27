"""Bounded asyncio task queue with worker lifecycle and result propagation.

This is an in-process execution primitive, not a durable broker. Persist work
before enqueueing when a task must survive process restarts.
"""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

T = TypeVar("T")
_STOP = object()


@dataclass(slots=True)
class _WorkItem(Generic[T]):
    operation: Callable[[], Awaitable[T]]
    result: asyncio.Future[T]


class AsyncTaskQueue:
    """Bounded worker pool; backpressure is applied to submitters."""

    def __init__(self, *, workers: int = 4, maxsize: int = 256) -> None:
        if workers < 1 or maxsize < 1:
            raise ValueError("workers and maxsize must be positive")
        self._worker_count = workers
        self._queue: asyncio.Queue[Any] = asyncio.Queue(maxsize=maxsize)
        self._tasks: list[asyncio.Task[None]] = []
        self._started = False
        self._closing = False
        self._close_task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        if self._started:
            return
        if self._closing:
            raise RuntimeError("queue has been closed")
        self._started = True
        self._tasks = [
            asyncio.create_task(self._worker(), name=f"autotrader-worker-{i}")
            for i in range(self._worker_count)
        ]

    async def submit(self, operation: Callable[[], Awaitable[T]]) -> T:
        if not self._started or self._closing:
            raise RuntimeError("queue is not accepting work")
        loop = asyncio.get_running_loop()
        future: asyncio.Future[T] = loop.create_future()
        await self._queue.put(_WorkItem(operation, future))
        return await future

    async def _worker(self) -> None:
        while True:
            item = await self._queue.get()
            try:
                if item is _STOP:
                    return
                work: _WorkItem[Any] = item
                if work.result.cancelled():
                    continue
                try:
                    value = await work.operation()
                except asyncio.CancelledError:
                    if not work.result.done():
                        work.result.cancel()
                    # A cancelled operation must not permanently remove a worker.
                except Exception as error:  # noqa: BLE001 - worker failures must reach the submitter
                    if not work.result.done():
                        work.result.set_exception(error)
                else:
                    if not work.result.done():
                        work.result.set_result(value)
            finally:
                self._queue.task_done()

    async def join(self) -> None:
        await self._queue.join()

    async def _finish_close(self) -> None:
        await self._queue.join()
        for _ in self._tasks:
            await self._queue.put(_STOP)
        await asyncio.gather(*self._tasks)
        self._tasks.clear()
        self._started = False

    async def close(self) -> None:
        if not self._started and self._close_task is None:
            return
        if self._close_task is None:
            self._closing = True
            self._close_task = asyncio.create_task(self._finish_close())
        await asyncio.shield(self._close_task)

    async def __aenter__(self) -> AsyncTaskQueue:  # noqa: PYI034
        await self.start()
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()
