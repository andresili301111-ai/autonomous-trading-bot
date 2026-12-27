"""Reconnectable async market-data streams with bounded retry backoff.

Wrap a venue/CCXT Pro async iterator without coupling the engine to a specific
WebSocket protocol. Cancellation is propagated immediately; retries are bounded
by default so a broken stream cannot silently loop forever.
"""
from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import AsyncIterator, Callable
from typing import TypeVar

T = TypeVar("T")
_LOGGER = logging.getLogger(__name__)


class StreamDisconnected(ConnectionError):
    """Raised when a market-data source ends without an explicit shutdown."""


class StreamRetriesExhausted(ConnectionError):
    """Raised after the configured number of consecutive stream failures."""

    def __init__(self, attempts: int) -> None:
        self.attempts = attempts
        super().__init__(f"market-data stream failed after {attempts} attempts")


class ReconnectingStream:
    """Expose an async source as a reconnecting iterator.

    The consumer applies natural backpressure: the source is not advanced until
    the consumer requests the next item. max_retries counts consecutive failed
    or disconnected sessions after the initial connection; None opts into
    unlimited retries.
    """

    def __init__(
        self,
        source_factory: Callable[[], AsyncIterator[T]],
        *,
        initial_backoff: float = 0.25,
        max_backoff: float = 10.0,
        max_retries: int | None = 5,
    ) -> None:
        if not callable(source_factory):
            raise TypeError("source_factory must be callable")
        if (
            not math.isfinite(initial_backoff)
            or not math.isfinite(max_backoff)
            or initial_backoff < 0
            or max_backoff < initial_backoff
        ):
            raise ValueError("backoff values must be finite, non-negative and ordered")
        if max_retries is not None and (
            isinstance(max_retries, bool) or not isinstance(max_retries, int)
            or max_retries < 0
        ):
            raise ValueError("max_retries must be a non-negative integer or None")
        self._source_factory = source_factory
        self._initial_backoff = initial_backoff
        self._max_backoff = max_backoff
        self._max_retries = max_retries

    def __aiter__(self) -> AsyncIterator[T]:
        return self._iterate()

    async def _iterate(self) -> AsyncIterator[T]:
        failures = 0
        while True:
            source = None
            try:
                source = self._source_factory()
                if not hasattr(source, "__aiter__"):
                    raise TypeError("source_factory must return an async iterator")
                async for item in source:
                    # A healthy data delivery breaks the consecutive-failure
                    # streak; isolated disconnects must not accumulate forever.
                    failures = 0
                    yield item
                raise StreamDisconnected("market-data source ended")
            except asyncio.CancelledError:
                raise
            except (TypeError, ValueError):
                raise
            except Exception as error:
                failures += 1
                if self._max_retries is not None and failures > self._max_retries:
                    raise StreamRetriesExhausted(failures) from error
                exponent = min(failures - 1, 30)
                delay = min(self._max_backoff, self._initial_backoff * (2**exponent))
                if delay:
                    await asyncio.sleep(delay)
            finally:
                # Closing the outer iterator does not automatically close an
                # async generator used by async-for. Release its websocket /
                # exchange resources on cancellation and consumer shutdown.
                close = getattr(source, "aclose", None)
                if callable(close):
                    try:
                        await close()
                    except asyncio.CancelledError:
                        raise
                    except Exception as error:  # noqa: BLE001
                        # Preserve the stream failure (or cancellation) that
                        # caused cleanup rather than masking it with close errors.
                        _LOGGER.debug("market-data source cleanup failed: %s", error)
