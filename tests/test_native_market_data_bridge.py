from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

import pytest

from autotrader.contracts import Bar
from autotrader.native import available
from autotrader.native.market_data import NativeMarketDataBridge, NativeStreamOverflow


def _bar(minute: int = 0) -> Bar:
    return Bar(
        symbol="BTC/USDT",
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
    assert event.payload["volume"] == "9E-20" or event.payload["volume"] == "9E-20"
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


def test_bridge_rejects_invalid_capacity_and_venue():
    with pytest.raises(ValueError, match="venue"):
        NativeMarketDataBridge("")
    with pytest.raises(ValueError, match="capacity"):
        NativeMarketDataBridge("bybit", capacity=True)
