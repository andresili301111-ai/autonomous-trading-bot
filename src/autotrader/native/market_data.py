"""Bridge async CCXT OHLCV batches through the optional native C++ stream core.

Prices and volume cross the binding boundary as decimal strings. The C++ layer
validates their lexical form and queues them without converting them to binary
floating point; the canonical Python Bar remains responsible for OHLC semantics.
"""
from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import datetime, timezone

from autotrader.contracts import Bar
from autotrader.engine.events import EventEnvelope, EventType
from autotrader.native import StreamProcessor, available, bar_event


class NativeStreamOverflow(RuntimeError):
    """The bounded native queue rejected part of a market-data batch."""


def _timestamp_ns(value: datetime) -> int:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("bar timestamp must be timezone-aware")
    delta = value.astimezone(timezone.utc) - datetime(1970, 1, 1, tzinfo=timezone.utc)
    return (
        delta.days * 86_400_000_000_000
        + delta.seconds * 1_000_000_000
        + delta.microseconds * 1_000
    )


class NativeMarketDataBridge:
    """Convert CCXT Bar batches into canonical events using C++ when available.

    The native queue is an in-memory validation/buffering boundary, not durable
    storage. Overflow fails the stream closed; it is never silently ignored.
    """

    def __init__(
        self,
        venue: str,
        *,
        capacity: int = 4096,
        use_native: bool = True,
    ) -> None:
        if not isinstance(venue, str) or not venue.strip():
            raise ValueError("venue must be a non-empty string")
        if isinstance(capacity, bool) or not isinstance(capacity, int) or capacity < 1:
            raise ValueError("capacity must be a positive integer")
        self.venue = venue
        self._native_enabled = use_native and available()
        self._processor = StreamProcessor(capacity) if self._native_enabled else None
        self._sequence = 0
        self._recent_bars: dict[tuple[str, int], tuple[str, str, str, str, str]] = {}

    @property
    def native_enabled(self) -> bool:
        return self._native_enabled

    def _remember_bar(
        self, key: tuple[str, int], fingerprint: tuple[str, str, str, str, str]
    ) -> None:
        self._recent_bars[key] = fingerprint
        if len(self._recent_bars) > 4096:
            self._recent_bars.pop(next(iter(self._recent_bars)))

    async def stream(
        self, batches: AsyncIterator[Sequence[Bar]]
    ) -> AsyncIterator[EventEnvelope]:
        async for batch in batches:
            incoming = tuple(batch)
            if not incoming:
                continue
            if any(not isinstance(bar, Bar) for bar in incoming):
                raise TypeError("market-data batches must contain Bar instances")

            # CCXT Pro may return its full candle cache on every update. Ignore
            # identical repeats, but pass changed values for the active candle.
            fresh: list[
                tuple[Bar, tuple[str, int], tuple[str, str, str, str, str]]
            ] = []
            pending_fingerprints: dict[
                tuple[str, int], tuple[str, str, str, str, str]
            ] = {}
            for bar in incoming:
                key = (bar.symbol, _timestamp_ns(bar.timestamp))
                fingerprint = (
                    str(bar.open),
                    str(bar.high),
                    str(bar.low),
                    str(bar.close),
                    "0" if bar.volume.is_zero() else str(bar.volume),
                )
                previous = pending_fingerprints.get(key, self._recent_bars.get(key))
                if previous == fingerprint:
                    continue
                pending_fingerprints[key] = fingerprint
                fresh.append((bar, key, fingerprint))
            if not fresh:
                continue

            bars = tuple(item[0] for item in fresh)
            first_sequence = self._sequence + 1

            if self._processor is None:
                self._sequence += len(bars)
                for offset, (bar, key, fingerprint) in enumerate(fresh):
                    yield self._to_event(
                        bar,
                        first_sequence + offset,
                        source="ccxt.python-fallback",
                    )
                    self._remember_bar(key, fingerprint)
                continue

            native_bars = [
                bar_event(
                    venue=self.venue,
                    symbol=bar.symbol,
                    timestamp_ns=_timestamp_ns(bar.timestamp),
                    sequence=first_sequence + offset,
                    open=str(bar.open),
                    high=str(bar.high),
                    low=str(bar.low),
                    close=str(bar.close),
                    volume="0" if bar.volume.is_zero() else str(bar.volume),
                )
                for offset, bar in enumerate(bars)
            ]
            accepted = self._processor.push_bars(native_bars)
            if accepted != len(native_bars):
                dropped = self._processor.dropped()
                # Discard the accepted prefix too: a partial candle batch must
                # not be mistaken for a complete market snapshot.
                self._processor.drain()
                raise NativeStreamOverflow(
                    f"native market queue accepted {accepted}/{len(native_bars)} bars; "
                    f"total dropped={dropped}"
                )

            drained = self._processor.drain()
            if len(drained) != len(bars):
                raise RuntimeError("native market queue returned an incomplete batch")
            self._sequence += len(bars)
            for offset, item in enumerate(drained):
                expected_sequence = first_sequence + offset
                if item["type"] != "bar" or item["sequence"] != expected_sequence:
                    raise RuntimeError("native market queue changed event type or order")
                bar = bars[offset]
                if item["symbol"] != bar.symbol:
                    raise RuntimeError("native market queue changed instrument identity")
                yield self._to_event(
                    bar,
                    expected_sequence,
                    source="ccxt.native",
                    values=item,
                )
                _, key, fingerprint = fresh[offset]
                self._remember_bar(key, fingerprint)

    def _to_event(
        self,
        bar: Bar,
        sequence: int,
        *,
        source: str,
        values: dict | None = None,
    ) -> EventEnvelope:
        data = values or {
            "open": str(bar.open),
            "high": str(bar.high),
            "low": str(bar.low),
            "close": str(bar.close),
            "volume": "0" if bar.volume.is_zero() else str(bar.volume),
        }
        return EventEnvelope(
            event_type=EventType.MARKET_DATA,
            source=source,
            payload={
                "sequence": sequence,
                "timestamp": bar.timestamp.isoformat(),
                "open": data["open"],
                "high": data["high"],
                "low": data["low"],
                "close": data["close"],
                "volume": data["volume"],
            },
            occurred_at=bar.timestamp,
            venue=self.venue,
            instrument_id=bar.symbol,
        )

class NativeCCXTMarketDataPort:
    """MarketDataPort implementation over async CCXT OHLCV subscriptions.

    Each instrument gets an independent reconnecting producer. The bounded
    asyncio queue applies consumer backpressure; any producer failure is
    propagated to the consumer and cancels sibling subscriptions.
    """

    def __init__(
        self,
        provider,
        venue: str,
        timeframe: str,
        *,
        capacity: int = 4096,
        queue_capacity: int = 4096,
        max_retries: int | None = 5,
        initial_backoff: float = 0.25,
        max_backoff: float = 10.0,
    ) -> None:
        import asyncio

        if not isinstance(venue, str) or not venue.strip():
            raise ValueError("venue must be a non-empty string")
        if not isinstance(timeframe, str) or not timeframe.strip():
            raise ValueError("timeframe must be a non-empty string")
        if isinstance(capacity, bool) or not isinstance(capacity, int) or capacity < 1:
            raise ValueError("capacity must be a positive integer")
        if isinstance(queue_capacity, bool) or not isinstance(queue_capacity, int) or queue_capacity < 1:
            raise ValueError("queue_capacity must be a positive integer")
        if not callable(getattr(provider, "watch_ohlcv", None)):
            raise TypeError("provider must expose watch_ohlcv")
        self._asyncio = asyncio
        self._provider = provider
        self._venue = venue
        self._timeframe = timeframe
        self._capacity = capacity
        self._queue_capacity = queue_capacity
        self._max_retries = max_retries
        self._initial_backoff = initial_backoff
        self._max_backoff = max_backoff

    async def stream(self, instruments: Sequence[str]) -> AsyncIterator[EventEnvelope]:
        from autotrader.market_stream import ReconnectingStream

        if isinstance(instruments, str):
            raise TypeError("instruments must be a sequence of symbols, not a string")
        symbols = tuple(dict.fromkeys(instruments))
        if not symbols:
            return
        if any(not isinstance(symbol, str) or not symbol.strip() for symbol in symbols):
            raise ValueError("instruments must contain non-empty symbols")

        queue = self._asyncio.Queue(maxsize=self._queue_capacity)
        finished = object()

        async def produce(symbol: str) -> None:
            bridge = NativeMarketDataBridge(
                self._venue,
                capacity=self._capacity,
            )
            source = ReconnectingStream(
                lambda: self._provider.watch_ohlcv(symbol, self._timeframe),
                initial_backoff=self._initial_backoff,
                max_backoff=self._max_backoff,
                max_retries=self._max_retries,
            )
            cancelled = False
            try:
                async for event in bridge.stream(source):
                    await queue.put(event)
            except self._asyncio.CancelledError:
                cancelled = True
                raise
            except Exception as error:  # noqa: BLE001 - forward provider failures to the stream consumer
                await queue.put(error)
            finally:
                if not cancelled:
                    await queue.put(finished)

        tasks = [self._asyncio.create_task(produce(symbol)) for symbol in symbols]
        completed = 0
        try:
            while completed < len(tasks):
                item = await queue.get()
                if item is finished:
                    completed += 1
                elif isinstance(item, BaseException):
                    raise item
                else:
                    yield item
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await self._asyncio.gather(*tasks, return_exceptions=True)

    async def close(self) -> None:
        """Close the owned async CCXT provider."""
        close = getattr(self._provider, "close", None)
        if callable(close):
            await close()
