import pytest

from autotrader.exchange_registry import ExchangeRegistry


class FakeAdapter:
    async def fetch_ohlcv(self, symbol, timeframe, *, limit=500):
        return (symbol, timeframe, limit)

    async def close(self):
        pass


@pytest.mark.asyncio
async def test_registry_fetches_multiple_timeframes():
    registry = ExchangeRegistry()
    registry.register("demo", "spot", FakeAdapter())
    result = await registry.fetch_timeframes(
        "demo", "spot", "BTC/USDT", ("1m", "5m", "1h"), limit=20
    )
    assert result == {
        "1m": ("BTC/USDT", "1m", 20),
        "5m": ("BTC/USDT", "5m", 20),
        "1h": ("BTC/USDT", "1h", 20),
    }


def test_registry_rejects_duplicate_and_unknown_adapters():
    registry = ExchangeRegistry()
    registry.register("demo", "spot", FakeAdapter())
    with pytest.raises(ValueError):
        registry.register("demo", "spot", FakeAdapter())
    with pytest.raises(LookupError):
        registry.get("unknown", "spot")
