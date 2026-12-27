from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from autotrader.contracts import Bar
from autotrader.native import available
from autotrader.native.market_data import (
    NativeCCXTMarketDataPort,
    NativeMarketDataBridge,
    NativeStreamOverflow,
)


def _bar(minute: int = 0, symbol: str = "BTC/USDT") -> Bar:
    return Bar(
        symbol=symbol,
        timestamp=datetime(2026, 12, 27, 10, minute, tzinfo=timezone.utc),
        open=Decimal("1.00000000000000000001"),
        high=Decimal("1.00000000000000000003"),
        low=Decimal("1.00000000000000000000"),
        close=Decimal("1.00000000000000000002"),
        volume=Decimal("0.00000000000000000009"),
    )


async def _batches(*items):
    for item in items:
        yield item


@pytest.mark.asyncio
async def test_python_fallback_preserves_decimal_text_and_event_metadata():
    bridge = NativeMarketDataBridge("bybit", use_native=False)
    events = [event async for event in bridge.stream(_batches((_bar(),)))]

    assert bridge.native_enabled is False
    assert len(events) == 1
    event = events[0]
    assert event.source == "ccxt.python-fallback"
    assert event.event_type.value == "market.data"
    assert event.venue == "bybit"
    assert event.instrument_id == "BTC/USDT"
    assert event.payload["close"] == "1.00000000000000000002"
    assert event.payload["volume"] == "9E-20"
    assert event.payload["sequence"] == 1


@pytest.mark.asyncio
@pytest.mark.skipif(not available(), reason="native extension is not built")
async def test_native_bridge_roundtrips_ohlcv_without_binary_float_conversion():
    bridge = NativeMarketDataBridge("binance", capacity=8)
    events = [event async for event in bridge.stream(_batches((_bar(), _bar(1))))]

    assert bridge.native_enabled is True
    assert [event.payload["sequence"] for event in events] == [1, 2]
    assert all(event.source == "ccxt.native" for event in events)
    assert events[0].payload["open"] == "1.00000000000000000001"
    assert events[0].payload["volume"] == "9E-20"


@pytest.mark.asyncio
@pytest.mark.skipif(not available(), reason="native extension is not built")
async def test_native_queue_overflow_fails_closed_instead_of_silently_dropping():
    bridge = NativeMarketDataBridge("okx", capacity=1)
    with pytest.raises(NativeStreamOverflow, match="accepted 1/2"):
        _ = [event async for event in bridge.stream(_batches((_bar(), _bar(1))))]


@pytest.mark.asyncio
async def test_market_data_port_multiplexes_symbols_and_cancels_cleanly():
    class FakeProvider:
        closed = False

        async def watch_ohlcv(self, symbol: str, timeframe: str):
            assert timeframe == "1m"
            yield (_bar(symbol=symbol),)
            await asyncio.Event().wait()

        async def close(self):
            self.closed = True

    provider = FakeProvider()
    port = NativeCCXTMarketDataPort(
        provider,
        "bybit",
        "1m",
        max_retries=0,
        initial_backoff=0,
    )
    iterator = port.stream(("BTC/USDT", "ETH/USDT"))
    events = [
        await asyncio.wait_for(anext(iterator), timeout=1),
        await asyncio.wait_for(anext(iterator), timeout=1),
    ]
    assert {event.instrument_id for event in events} == {"BTC/USDT", "ETH/USDT"}
    await iterator.aclose()
    await port.close()
    assert provider.closed is True


def test_bridge_rejects_invalid_capacity_and_venue():
    with pytest.raises(ValueError, match="venue"):
        NativeMarketDataBridge("")
    with pytest.raises(ValueError, match="capacity"):
        NativeMarketDataBridge("bybit", capacity=True)


@pytest.mark.asyncio
async def test_bridge_deduplicates_unchanged_ccxt_candle_cache_but_keeps_updates():
    initial = _bar()
    revised = replace(
        initial,
        high=Decimal("1.00000000000000000005"),
        close=Decimal("1.00000000000000000004"),
    )
    bridge = NativeMarketDataBridge("bybit", use_native=False)
    events = [
        event
        async for event in bridge.stream(
            _batches((initial,), (initial,), (revised,), (revised,))
        )
    ]

    assert len(events) == 2
    assert [event.payload["sequence"] for event in events] == [1, 2]
    assert events[0].payload["close"] == "1.00000000000000000002"
    assert events[1].payload["close"] == "1.00000000000000000004"


@pytest.mark.asyncio
@pytest.mark.skipif(not available(), reason="native extension is not built")
async def test_native_overflow_does_not_mark_undelivered_bars_as_seen():
    bridge = NativeMarketDataBridge("okx", capacity=1)
    with pytest.raises(NativeStreamOverflow):
        _ = [
            event
            async for event in bridge.stream(_batches((_bar(), _bar(1))))
        ]

    recovered = [
        event
        async for event in bridge.stream(_batches((_bar(1),), (_bar(),)))
    ]
    assert len(recovered) == 2
    assert [event.payload["sequence"] for event in recovered] == [1, 2]
    assert [event.payload["timestamp"] for event in recovered] == [
        _bar(1).timestamp.isoformat(),
        _bar().timestamp.isoformat(),
    ]
