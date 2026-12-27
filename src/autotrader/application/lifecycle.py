"""Minimal lifecycle manager with deterministic startup and shutdown."""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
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
                for hook in reversed(self._shutdown[:completed]):
                    try:
                        await hook()
                    except Exception:
                        pass
                raise
            self._state = EngineState.RUNNING

    async def stop(self) -> None:
        async with self._lock:
            if self._state is EngineState.STOPPED:
                return
            self._state = EngineState.STOPPING
            errors: list[Exception] = []
            for hook in reversed(self._shutdown):
                try:
                    await hook()
                except Exception as error:
                    errors.append(error)
            self._state = EngineState.FAILED if errors else EngineState.STOPPED
            if errors:
                raise RuntimeError(f"engine shutdown failed in {len(errors)} hook(s)") from errors[0]
