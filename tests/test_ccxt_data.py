from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from autotrader.ccxt_data import CCXTMarketDataProvider


class FakeExchange:
    def __init__(self):
        self.sandbox = False
        self.closed = False
        self.ohlcv_calls = []

    def set_sandbox_mode(self, enabled):
        self.sandbox = enabled

    def load_markets(self):
        return {
            "BTC/USDT": {"spot": True, "swap": False, "active": True,
                         "base": "BTC", "quote": "USDT"},
            "BTC/USDT:USDT": {"spot": False, "swap": True, "active": True,
                              "base": "BTC", "quote": "USDT"},
            "OLD/USDT": {"spot": True, "active": False,
                         "base": "OLD", "quote": "USDT"},
        }

    def fetch_ohlcv(self, symbol, timeframe, since, limit):
        self.ohlcv_calls.append((since, limit))
        return [[since, 100, 101, 99, 100.5, 12]]

    def close(self):
        self.closed = True


def test_provider_filters_market_type_and_inactive_markets():
    provider = CCXTMarketDataProvider("fake", exchange=FakeExchange())
    assert [item["symbol"] for item in provider.list_markets()] == ["BTC/USDT"]


def test_provider_normalizes_ohlcv_to_bar():
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    provider = CCXTMarketDataProvider("fake", exchange=FakeExchange())
    bars = provider.get_bars("BTC/USDT", start, start + timedelta(minutes=5), "1m")
    assert bars[0].close == Decimal("100.5")
    assert bars[0].volume == Decimal(12)


def test_sandbox_and_close():
    exchange = FakeExchange()
    provider = CCXTMarketDataProvider("fake", sandbox=True, exchange=exchange)
    assert exchange.sandbox
    provider.close()
    assert exchange.closed


def test_invalid_market_type_is_rejected():
    with pytest.raises(ValueError):
        CCXTMarketDataProvider("fake", market_type="margin", exchange=FakeExchange())



class PaginatedExchange(FakeExchange):
    def __init__(self, pages):
        super().__init__()
        self.pages = list(pages)

    def fetch_ohlcv(self, symbol, timeframe, since, limit):
        self.ohlcv_calls.append((since, limit))
        return self.pages.pop(0) if self.pages else []


def test_provider_fetches_all_pages_for_requested_range():
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    first = int(start.timestamp() * 1000)
    second = first + 60_000
    third = second + 60_000
    exchange = PaginatedExchange([
        [[first, 100, 101, 99, 100, 10], [second, 101, 102, 100, 101, 11]],
        [[second, 101, 102, 100, 101, 11], [third, 102, 103, 101, 102, 12]],
    ])
    provider = CCXTMarketDataProvider("fake", exchange=exchange)
    bars = provider.get_bars(
        "BTC/USDT", start, start + timedelta(minutes=3), "1m", limit=2
    )
    assert [bar.timestamp.timestamp() for bar in bars] == [
        start.timestamp(), start.timestamp() + 60, start.timestamp() + 120
    ]
    assert len(exchange.ohlcv_calls) == 3
    assert exchange.ohlcv_calls[1][0] == second + 1
    assert exchange.ohlcv_calls[2][0] == third + 1


def test_provider_rejects_full_page_pagination_without_progress():
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    timestamp = int(start.timestamp() * 1000)
    repeated_page = [
        [timestamp, 100, 101, 99, 100, 10],
        [timestamp, 100, 101, 99, 100, 10],
    ]
    exchange = PaginatedExchange([repeated_page, repeated_page])
    provider = CCXTMarketDataProvider("fake", exchange=exchange)
    with pytest.raises(RuntimeError, match="no forward progress"):
        provider.get_bars(
            "BTC/USDT", start, start + timedelta(minutes=5), "1m", limit=2
        )



def test_sandbox_initialization_closes_exchange_when_mode_is_unsupported():
    class NoSandbox:
        closed = False
        def close(self):
            self.closed = True

    exchange = NoSandbox()
    with pytest.raises(ValueError, match="does not expose sandbox mode"):
        CCXTMarketDataProvider("fake", sandbox=True, exchange=exchange)
    assert exchange.closed


def test_sandbox_initialization_closes_exchange_when_switch_fails():
    class BrokenSandbox:
        closed = False
        def set_sandbox_mode(self, enabled):
            raise RuntimeError("sandbox switch failed")
        def close(self):
            self.closed = True

    exchange = BrokenSandbox()
    with pytest.raises(RuntimeError, match="sandbox switch failed"):
        CCXTMarketDataProvider("fake", sandbox=True, exchange=exchange)
    assert exchange.closed



def test_provider_continues_when_exchange_caps_page_below_requested_limit():
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    first = int(start.timestamp() * 1000)
    second = first + 60_000
    third = second + 60_000
    exchange = PaginatedExchange([
        [[first, 100, 101, 99, 100, 10], [second, 101, 102, 100, 101, 11]],
        [[third, 102, 103, 101, 102, 12]],
        [],
    ])
    provider = CCXTMarketDataProvider("fake", exchange=exchange)
    bars = provider.get_bars(
        "BTC/USDT", start, start + timedelta(minutes=5), "1m", limit=5
    )
    assert len(bars) == 3
    assert len(exchange.ohlcv_calls) == 3



@pytest.mark.parametrize("page", [
    [[1, 100, 101, 99, 100, 10]],
    [[0, 100, 101, 99, 100, 10]],
])
def test_provider_rejects_pages_that_do_not_advance_cursor(page):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    first = int(start.timestamp() * 1000)
    exchange = PaginatedExchange([
        [[first, 100, 101, 99, 100, 10]],
        page,
    ])
    provider = CCXTMarketDataProvider("fake", exchange=exchange)
    with pytest.raises(RuntimeError, match="no forward progress"):
        provider.get_bars(
            "BTC/USDT", start, start + timedelta(minutes=5), "1m", limit=5
        )
