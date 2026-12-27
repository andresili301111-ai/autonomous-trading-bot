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
        self._completed_startups = 0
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
                    self._completed_startups = completed
            except asyncio.CancelledError:
                self._state = EngineState.FAILED
                # Cancellation must not strand resources from earlier completed hooks.
                for hook in reversed(self._shutdown[:completed]):
                    with suppress(Exception, asyncio.CancelledError):
                        await hook()
                self._completed_startups = 0
                raise
            except Exception:
                self._state = EngineState.FAILED
                # Roll back only resources whose startup hook completed.
                for hook in reversed(self._shutdown[:completed]):
                    with suppress(Exception):
                        await hook()
                self._completed_startups = 0
                raise
            self._state = EngineState.RUNNING

    async def stop(self) -> None:
        async with self._lock:
            if self._state is EngineState.STOPPED:
                return
            self._state = EngineState.STOPPING
            hooks = tuple(reversed(self._shutdown[:self._completed_startups]))
            # Every cleanup hook gets a chance, even if an earlier one fails.
            self._completed_startups = 0
            first_error: Exception | None = None
            for hook in hooks:
                try:
                    await hook()
                except Exception as error:  # noqa: BLE001 - attempt every cleanup hook.
                    if first_error is None:
                        first_error = error
            if first_error is not None:
                self._state = EngineState.FAILED
                raise first_error
            self._state = EngineState.STOPPED
