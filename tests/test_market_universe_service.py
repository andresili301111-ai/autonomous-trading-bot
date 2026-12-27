import asyncio
from datetime import timedelta
from types import MappingProxyType

import pytest

from autotrader.market_universe_service import MarketUniverseService


class FakeRegistry:
    def __init__(self):
        self.results = {"binance:spot": ("BTC/USDT",)}
        self.fail = False
        self.calls = 0
        self.second_scan = asyncio.Event()

    async def scan_all(self, filters):
        self.calls += 1
        if self.calls >= 2:
            self.second_scan.set()
        if self.fail:
            raise ConnectionError("exchange unavailable")
        return self.results


def test_refresh_publishes_immutable_versioned_snapshot():
    async def scenario():
        registry = FakeRegistry()
        service = MarketUniverseService(registry)
        first = await service.refresh()
        assert first.revision == 1
        assert first.markets["binance:spot"] == ("BTC/USDT",)
        assert isinstance(first.markets, MappingProxyType)
        with pytest.raises(TypeError):
            first.markets["other"] = ()

        registry.results = {"bybit:swap": ("ETH/USDT:USDT",)}
        second = await service.refresh()
        assert second.revision == 2
        assert tuple(second.markets) == ("bybit:swap",)
        assert service.snapshot is second
        assert service.last_error is None

    asyncio.run(scenario())


def test_failed_refresh_preserves_last_good_snapshot():
    async def scenario():
        registry = FakeRegistry()
        service = MarketUniverseService(registry)
        first = await service.refresh()
        registry.fail = True
        with pytest.raises(ConnectionError, match="unavailable"):
            await service.refresh()
        assert service.snapshot is first
        assert service.snapshot.revision == 1
        assert "ConnectionError" in service.last_error

    asyncio.run(scenario())


def test_empty_registry_result_is_not_published_as_a_valid_snapshot():
    async def scenario():
        registry = FakeRegistry()
        registry.results = {}
        service = MarketUniverseService(registry)
        with pytest.raises(RuntimeError, match="no exchange"):
            await service.refresh()
        assert service.snapshot is None
        assert service.last_error is not None

    asyncio.run(scenario())


def test_staleness_uses_aware_clock_and_positive_threshold():
    async def scenario():
        registry = FakeRegistry()
        service = MarketUniverseService(registry)
        assert service.is_stale(10)
        snapshot = await service.refresh()
        assert not service.is_stale(10, now=snapshot.created_at + timedelta(seconds=9))
        assert service.is_stale(10, now=snapshot.created_at + timedelta(seconds=11))
        with pytest.raises(ValueError, match="timezone-aware"):
            service.is_stale(10, now=snapshot.created_at.replace(tzinfo=None))
        with pytest.raises(ValueError):
            service.is_stale(0)

    asyncio.run(scenario())


def test_background_service_refreshes_and_stops_cleanly():
    async def scenario():
        registry = FakeRegistry()
        service = MarketUniverseService(registry, refresh_interval_seconds=0.01)
        task = service.start()
        with pytest.raises(RuntimeError, match="already running"):
            service.start()
        await asyncio.wait_for(registry.second_scan.wait(), timeout=1)
        await service.stop()
        assert task.done()
        assert registry.calls >= 2
        assert service.snapshot is not None
        assert service.snapshot.revision >= 2
        restarted = service.start()
        await service.stop()
        assert restarted.done()

    asyncio.run(scenario())


@pytest.mark.parametrize("interval", [0, -1, float("inf"), True, "1"])
def test_refresh_interval_must_be_finite_positive_number(interval):
    with pytest.raises(ValueError):
        MarketUniverseService(FakeRegistry(), refresh_interval_seconds=interval)
