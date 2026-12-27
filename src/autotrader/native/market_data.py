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

    @property
    def native_enabled(self) -> bool:
        return self._native_enabled

    async def stream(
        self, batches: AsyncIterator[Sequence[Bar]]
    ) -> AsyncIterator[EventEnvelope]:
        async for batch in batches:
            bars = tuple(batch)
            if not bars:
                continue
            if any(not isinstance(bar, Bar) for bar in bars):
                raise TypeError("market-data batches must contain Bar instances")

            first_sequence = self._sequence + 1
            self._sequence += len(bars)

            if self._processor is None:
                for offset, bar in enumerate(bars):
                    yield self._to_event(
                        bar,
                        first_sequence + offset,
                        source="ccxt.python-fallback",
                    )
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
                    volume=str(bar.volume),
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
            "volume": str(bar.volume),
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
