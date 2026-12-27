from decimal import Decimal

import pytest

from autotrader.market_universe import MarketUniverseScanner, UniverseFilters


class FakeExchange:
    id = "demo"

    async def load_markets(self):
        return {
            "BTC/USDT": {"spot": True, "active": True, "base": "BTC", "quote": "USDT",
                         "limits": {"amount": {"min": "0.001"}, "cost": {"min": "5"}},
                         "precision": {"amount": 3, "price": 2}},
            "ETH/USDT:USDT": {"swap": True, "active": True, "base": "ETH", "quote": "USDT",
                              "linear": True},
            "OLD/USDT": {"spot": True, "active": False, "base": "OLD", "quote": "USDT"},
        }

    async def fetch_tickers(self, symbols=None):
        return {
            "BTC/USDT": {"bid": "99", "ask": "101", "last": "100", "quoteVolume": "100000"},
            "ETH/USDT:USDT": {"bid": "9.99", "ask": "10.01", "last": "10", "quoteVolume": "50000"},
        }


@pytest.mark.asyncio
async def test_scan_filters_inactive_liquidity_and_spread():
    scanner = MarketUniverseScanner(FakeExchange())
    found = await scanner.scan(UniverseFilters(
        market_types=("spot", "swap"), quote_currencies=("USDT",),
        min_quote_volume=Decimal("1000"), max_spread_pct=Decimal("0.3"),
    ))
    assert [item.symbol for item in found] == ["ETH/USDT:USDT"]
    assert found[0].market_type == "swap"
    assert found[0].linear is True


@pytest.mark.asyncio
async def test_scan_rejects_missing_spread_when_spread_limit_is_set():
    class NoBidAsk(FakeExchange):
        async def fetch_tickers(self, symbols=None):
            return {"BTC/USDT": {"last": 100, "quoteVolume": 10000}}
    found = await MarketUniverseScanner(NoBidAsk()).scan(UniverseFilters(
        market_types=("spot",), max_spread_pct=Decimal("1")
    ))
    assert found == ()



@pytest.mark.asyncio
async def test_fetch_tickers_type_error_is_not_retried_without_symbols():
    class BrokenTicker(FakeExchange):
        def __init__(self):
            self.calls = 0

        async def fetch_tickers(self, symbols=None):
            self.calls += 1
            raise TypeError("internal adapter bug")

    exchange = BrokenTicker()
    with pytest.raises(TypeError, match="internal adapter bug"):
        await MarketUniverseScanner(exchange).scan(UniverseFilters(
            market_types=("spot",)
        ))
    assert exchange.calls == 1


@pytest.mark.asyncio
async def test_require_bid_ask_checks_ticker_fields_not_orderbook_depth():
    found = await MarketUniverseScanner(FakeExchange()).scan(UniverseFilters(
        market_types=("spot",), require_bid_ask=True
    ))
    assert [item.symbol for item in found] == ["BTC/USDT"]
