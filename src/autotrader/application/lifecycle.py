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
        self._pending_shutdown_indices: set[int] = set()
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
                    if completed <= len(self._shutdown):
                        self._pending_shutdown_indices.add(completed - 1)
            except asyncio.CancelledError:
                self._state = EngineState.FAILED
                await self._rollback_startup()
                raise
            except Exception:
                self._state = EngineState.FAILED
                await self._rollback_startup()
                raise
            self._state = EngineState.RUNNING

    async def _rollback_startup(self) -> None:
        for index in sorted(self._pending_shutdown_indices, reverse=True):
            try:
                await self._shutdown[index]()
            except (Exception, asyncio.CancelledError):  # noqa: BLE001, S112 - retain failed hooks for retry.
                continue
            self._pending_shutdown_indices.discard(index)

    async def stop(self) -> None:
        async with self._lock:
            if self._state is EngineState.STOPPED:
                return
            self._state = EngineState.STOPPING
            first_error: Exception | None = None
            cancellation: asyncio.CancelledError | None = None
            for index in sorted(self._pending_shutdown_indices, reverse=True):
                cleanup_task = asyncio.ensure_future(self._shutdown[index]())
                try:
                    await asyncio.shield(cleanup_task)
                except asyncio.CancelledError as error:
                    if cancellation is None:
                        cancellation = error
                    # Let the current cleanup finish even though its caller was cancelled.
                    try:
                        await cleanup_task
                    except asyncio.CancelledError as cleanup_error:
                        if cancellation is None:
                            cancellation = cleanup_error
                    except Exception as cleanup_error:  # noqa: BLE001 - retry failed hooks later.
                        if first_error is None:
                            first_error = cleanup_error
                    else:
                        self._pending_shutdown_indices.discard(index)
                except Exception as error:  # noqa: BLE001 - attempt every cleanup hook.
                    if first_error is None:
                        first_error = error
                else:
                    self._pending_shutdown_indices.discard(index)
            if cancellation is not None:
                self._state = EngineState.FAILED
                raise cancellation
            if first_error is not None:
                self._state = EngineState.FAILED
                raise first_error
            if self._pending_shutdown_indices:
                self._state = EngineState.FAILED
                raise RuntimeError("engine cleanup remains incomplete")
            self._state = EngineState.STOPPED
