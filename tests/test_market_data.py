from datetime import datetime, timezone

import pytest

from autotrader.market_data import fetch_binance_klines


class FakeResponse:
    ok = True
    status = 200

    def __init__(self, payload):
        self.payload = payload

    async def json(self):
        return self.payload


@pytest.mark.asyncio
async def test_binance_adapter_normalizes_public_ohlcv():
    payload = [[
        1609459200000, "100.0", "105.0", "99.0", "103.0", "12.5",
        1609459259999, "0", 10, "0", "0", "0",
    ]]

    async def fake_fetcher(url):
        assert "symbol=BTCUSDT" in url
        assert "interval=1m" in url
        return FakeResponse(payload)

    bars = await fetch_binance_klines("BTCUSDT", "1m", 1, fetcher=fake_fetcher)

    assert len(bars) == 1
    assert bars[0].symbol == "BTCUSDT"
    assert bars[0].close == 103
    assert bars[0].timestamp == datetime(2021, 1, 1, tzinfo=timezone.utc)


@pytest.mark.asyncio
async def test_binance_adapter_rejects_open_candle():
    payload = [[
        1609459200000, "100", "105", "99", "103", "12",
        9999999999999, "0", 10, "0", "0", "0",
    ]]

    async def fake_fetcher(_url):
        return FakeResponse(payload)

    with pytest.raises(ValueError, match="no closed candles"):
        await fetch_binance_klines("BTCUSDT", "1m", 1, fetcher=fake_fetcher)


@pytest.mark.asyncio
async def test_binance_adapter_rejects_invalid_symbol():
    with pytest.raises(ValueError, match="symbol"):
        await fetch_binance_klines("BTC/USDT", fetcher=lambda _url: None)
