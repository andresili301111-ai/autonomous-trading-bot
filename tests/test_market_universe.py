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
        min_quote_volume=Decimal(1000), max_spread_pct=Decimal("0.3"),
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
        market_types=("spot",), max_spread_pct=Decimal(1)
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


@pytest.mark.asyncio
async def test_orderbook_depth_filter_requires_both_sides_and_records_depth():
    class WithOrderBook(FakeExchange):
        def __init__(self):
            self.book_calls = []

        async def fetch_order_book(self, symbol, limit=None):
            self.book_calls.append((symbol, limit))
            if symbol == "BTC/USDT":
                return {
                    "bids": [[100, 2], [99, 1]],
                    "asks": [[101, 2], [102, 1]],
                }
            return {
                "bids": [[10, 1]],
                "asks": [[10.1, 1]],
            }

    exchange = WithOrderBook()
    found = await MarketUniverseScanner(exchange, concurrency=1).scan(UniverseFilters(
        market_types=("spot", "swap"),
        min_orderbook_depth_quote=Decimal(150),
        orderbook_limit=10,
    ))
    assert [item.symbol for item in found] == ["BTC/USDT"]
    assert found[0].bid_depth_quote == Decimal(299)
    assert found[0].ask_depth_quote == Decimal(304)
    assert exchange.book_calls == [("BTC/USDT", 10), ("ETH/USDT:USDT", 10)]


@pytest.mark.asyncio
async def test_linear_derivative_depth_converts_contracts_to_base_before_quote_notional():
    class LinearContracts(FakeExchange):
        async def load_markets(self):
            return {
                "BTC/USDT:USDT": {
                    "swap": True, "spot": False, "linear": True, "inverse": False,
                    "contractSize": "0.001", "active": True, "base": "BTC", "quote": "USDT",
                }
            }

        async def fetch_tickers(self, symbols=None):
            return {"BTC/USDT:USDT": {"bid": "100", "ask": "101", "last": "100", "quoteVolume": "100000"}}

        async def fetch_order_book(self, symbol, limit=None):
            return {"bids": [[100, 10]], "asks": [[101, 10]]}

    found = await MarketUniverseScanner(LinearContracts()).scan(UniverseFilters(
        market_types=("swap",), min_orderbook_depth_quote=Decimal("100")
    ))
    assert found == ()


@pytest.mark.asyncio
async def test_inverse_derivative_depth_uses_quote_contract_value_not_price_times_contracts():
    class InverseContracts(FakeExchange):
        async def load_markets(self):
            return {
                "BTC/USD:BTC": {
                    "swap": True, "spot": False, "linear": False, "inverse": True,
                    "contractSize": "100", "active": True, "base": "BTC", "quote": "USD",
                }
            }

        async def fetch_tickers(self, symbols=None):
            return {"BTC/USD:BTC": {"bid": "50000", "ask": "50001", "last": "50000", "quoteVolume": "100000"}}

        async def fetch_order_book(self, symbol, limit=None):
            return {"bids": [[50000, 2]], "asks": [[50001, 2]]}

    found = await MarketUniverseScanner(InverseContracts()).scan(UniverseFilters(
        market_types=("swap",), min_orderbook_depth_quote=Decimal("150")
    ))
    assert len(found) == 1
    assert found[0].symbol == "BTC/USD:BTC"


@pytest.mark.asyncio
async def test_derivative_depth_is_rejected_when_contract_size_is_missing():
    class MissingContractSize(FakeExchange):
        async def fetch_order_book(self, symbol, limit=None):
            return {"bids": [[100, 100]], "asks": [[101, 100]]}

    found = await MarketUniverseScanner(MissingContractSize()).scan(UniverseFilters(
        market_types=("swap",), min_orderbook_depth_quote=Decimal(1)
    ))
    assert found == ()


@pytest.mark.asyncio
async def test_orderbook_depth_filter_fails_explicitly_when_unsupported():
    with pytest.raises(NotImplementedError, match="fetch_order_book"):
        await MarketUniverseScanner(FakeExchange()).scan(UniverseFilters(
            market_types=("spot",),
            min_orderbook_depth_quote=Decimal(1),
        ))


@pytest.mark.parametrize("value", [Decimal(-1), Decimal("NaN"), 1.0, True])
def test_universe_filters_reject_invalid_depth_threshold(value):
    with pytest.raises(ValueError, match="min_orderbook_depth_quote"):
        UniverseFilters(min_orderbook_depth_quote=value)


@pytest.mark.parametrize("limit", [0, -1, True, 1001, 1.5])
def test_universe_filters_reject_invalid_orderbook_limit(limit):
    with pytest.raises(ValueError, match="orderbook_limit"):
        UniverseFilters(orderbook_limit=limit)


@pytest.mark.asyncio
async def test_active_only_excludes_markets_with_unknown_active_status():
    class UnknownActive(FakeExchange):
        async def load_markets(self):
            markets = await super().load_markets()
            markets["UNKNOWN/USDT"] = {
                "spot": True, "active": None, "base": "UNKNOWN", "quote": "USDT"
            }
            markets["MISSING/USDT"] = {
                "spot": True, "base": "MISSING", "quote": "USDT"
            }
            return markets

        async def fetch_tickers(self, symbols=None):
            tickers = await super().fetch_tickers(symbols)
            tickers["UNKNOWN/USDT"] = {"last": 1, "quoteVolume": 10000}
            tickers["MISSING/USDT"] = {"last": 1, "quoteVolume": 10000}
            return tickers

    scanner = MarketUniverseScanner(UnknownActive())
    active = await scanner.scan(UniverseFilters(market_types=("spot",)))
    assert [item.symbol for item in active] == ["BTC/USDT"]

    include_unknown = await scanner.scan(UniverseFilters(
        market_types=("spot",), active_only=False
    ))
    statuses = {item.symbol: item.active for item in include_unknown}
    assert statuses["UNKNOWN/USDT"] is None
    assert statuses["MISSING/USDT"] is None
