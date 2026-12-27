"""Minimal lifecycle manager with deterministic startup and shutdown."""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from contextlib import suppress
from enum import Enum


class EngineState(str, Enum):
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    FAILED = "failed"


Hook = Callable[[], Awaitable[None]]


class EngineLifecycle:
    def __init__(self, *, startup: Sequence[Hook] = (), shutdown: Sequence[Hook] = ()) -> None:
        self._startup = tuple(startup)
        self._shutdown = tuple(shutdown)
        self._state = EngineState.STOPPED
        self._lock = asyncio.Lock()

    @property
    def state(self) -> EngineState:
        return self._state

    async def start(self) -> None:
        async with self._lock:
            if self._state is EngineState.RUNNING:
                return
            if self._state is not EngineState.STOPPED:
                raise RuntimeError(f"cannot start engine from {self._state}")
            self._state = EngineState.STARTING
            completed = 0
            try:
                for hook in self._startup:
                    await hook()
                    completed += 1
            except Exception:
                self._state = EngineState.FAILED
                # Best-effort rollback: preserve the original startup exception.
                for hook in reversed(self._shutdown[:completed]):
                    with suppress(Exception):
                        await hook()
                raise
            self._state = EngineState.RUNNING

    async def stop(self) -> None:
        async with self._lock:
            if self._state is EngineState.STOPPED:
                return
            self._state = EngineState.STOPPING
            try:
                for hook in reversed(self._shutdown):
                    await hook()
            except Exception:
                self._state = EngineState.FAILED
                raise
            self._state = EngineState.STOPPED
