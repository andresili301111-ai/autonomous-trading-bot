from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from autotrader.ccxt_data import CCXTMarketDataProvider


class FakeExchange:
    def __init__(self):
        self.sandbox = False
        self.closed = False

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
    assert bars[0].volume == Decimal("12")


def test_sandbox_and_close():
    exchange = FakeExchange()
    provider = CCXTMarketDataProvider("fake", sandbox=True, exchange=exchange)
    assert exchange.sandbox
    provider.close()
    assert exchange.closed


def test_invalid_market_type_is_rejected():
    with pytest.raises(ValueError):
        CCXTMarketDataProvider("fake", market_type="margin", exchange=FakeExchange())
