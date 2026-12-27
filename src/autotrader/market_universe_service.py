"""Periodic market-universe refresh with atomic last-known-good snapshots."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import isfinite
from types import MappingProxyType
from collections.abc import Mapping

from autotrader.market_universe import MarketCandidate, UniverseFilters


logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class MarketUniverseSnapshot:
    """One complete, immutable scanner result across all registered adapters."""

    revision: int
    created_at: datetime
    markets: Mapping[str, tuple[MarketCandidate, ...]]


class MarketUniverseService:
    """Refresh all configured exchange universes without publishing partial state.

    A failed exchange scan leaves the previous complete snapshot untouched.
    The background loop records the error and retries after the configured
    interval; it never replaces good data with an empty failure result.
    """

    def __init__(
        self,
        registry: object,
        *,
        filters: UniverseFilters | None = None,
        refresh_interval_seconds: float = 60.0,
    ) -> None:
        if (
            isinstance(refresh_interval_seconds, bool)
            or not isinstance(refresh_interval_seconds, (int, float))
            or not isfinite(refresh_interval_seconds)
            or refresh_interval_seconds <= 0
        ):
            raise ValueError("refresh_interval_seconds must be finite and positive")
        if not callable(getattr(registry, "scan_all", None)):
            raise TypeError("registry must provide an async scan_all method")
        self._registry = registry
        self._filters = filters or UniverseFilters()
        self._interval = float(refresh_interval_seconds)
        self._snapshot: MarketUniverseSnapshot | None = None
        self._last_error: str | None = None
        self._revision = 0
        self._refresh_lock = asyncio.Lock()
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    @property
    def snapshot(self) -> MarketUniverseSnapshot | None:
        return self._snapshot

    @property
    def last_error(self) -> str | None:
        return self._last_error

    def is_stale(
        self,
        max_age_seconds: float,
        *,
        now: datetime | None = None,
    ) -> bool:
        """Return true when no snapshot exists or its age exceeds the threshold."""
        if (
            isinstance(max_age_seconds, bool)
            or not isinstance(max_age_seconds, (int, float))
            or not isfinite(max_age_seconds)
            or max_age_seconds <= 0
        ):
            raise ValueError("max_age_seconds must be finite and positive")
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None or current.utcoffset() is None:
            raise ValueError("now must be timezone-aware")
        if self._snapshot is None:
            return True
        return current - self._snapshot.created_at > timedelta(seconds=max_age_seconds)

    async def refresh(self) -> MarketUniverseSnapshot:
        """Fetch all exchange universes and atomically publish one complete result."""
        async with self._refresh_lock:
            try:
                result = await self._registry.scan_all(self._filters)
                if not result:
                    raise RuntimeError("no exchange market-universe results were returned")
                normalized = {
                    key: tuple(candidates)
                    for key, candidates in result.items()
                }
                snapshot = MarketUniverseSnapshot(
                    revision=self._revision + 1,
                    created_at=datetime.now(timezone.utc),
                    markets=MappingProxyType(normalized),
                )
            except Exception as error:
                self._last_error = f"{type(error).__name__}: {error}"
                raise

            self._revision = snapshot.revision
            self._snapshot = snapshot
            self._last_error = None
            return snapshot

    def start(self) -> asyncio.Task[None]:
        """Start the refresh loop; the first scan begins immediately."""
        if self._task is not None and not self._task.done():
            raise RuntimeError("market-universe service is already running")
        self._stop_event.clear()
        self._task = asyncio.create_task(self.run())
        return self._task

    async def run(self) -> None:
        """Refresh immediately, then continue at the configured interval."""
        while not self._stop_event.is_set():
            try:
                await self.refresh()
            except Exception as error:  # noqa: BLE001 - venue adapters expose heterogeneous errors
                # refresh() records the error; log it and retain the last good snapshot.
                logger.warning("market-universe refresh failed; retaining last snapshot: %s", error)
            try:
                await asyncio.wait_for(
                    self._stop_event.wait(),
                    timeout=self._interval,
                )
            except asyncio.TimeoutError:
                continue

    async def stop(self) -> None:
        """Stop the background loop and wait for an in-flight scan to finish."""
        task = self._task
        if task is None:
            return
        self._stop_event.set()
        await task
        self._task = None
