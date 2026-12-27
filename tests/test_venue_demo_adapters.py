from decimal import Decimal

import pytest

from autotrader.exchanges.protocols import ExchangeAdapter, ReadOnlyExchangeAdapter
from autotrader.order_constraints import MarketOrderConstraints
from autotrader.exchanges import (
    BinanceSpotDemoAdapter,
    BybitDerivativesDemoAdapter,
    DemoCredentials,
    OKXSpotDemoAdapter,
)


class FakeExchange:
    def __init__(self):
        self.switched = []
        self.has = {"createOrder": True, "cancelOrder": True, "fetchOpenOrders": True}
        self.features = {"spot": {"createOrder": {"market": True, "limit": True}}}

    def enable_demo_trading(self, enabled):
        self.switched.append(("demo", enabled))

    def set_sandbox_mode(self, enabled):
        self.switched.append(("sandbox", enabled))

    async def fetch_ticker(self, symbol):
        return {"symbol": symbol, "last": "100"}

    async def fetch_order_book(self, symbol, limit=None):
        return {"symbol": symbol, "bids": [[99, 1]], "asks": [[101, 1]]}

    async def fetch_ohlcv(self, symbol, timeframe, limit=500):
        return [[1, "1", "2", "0.5", "1.5", "10"]]

    async def watch_ticker(self, symbol):
        return {"symbol": symbol, "last": "100"}

    async def watch_order_book(self, symbol, limit=None):
        return {"symbol": symbol, "bids": [[99, 1]], "asks": [[101, 1]]}

    async def load_markets(self):
        return {
            "BTC/USDT": {
                "id": "BTCUSDT", "base": "BTC", "quote": "USDT",
                "spot": True, "swap": False, "future": False, "active": True,
                "precision": {"amount": 6, "price": 2},
                "limits": {"amount": {"min": 0.00001}, "cost": {"min": 5}},
            }
        }

    async def fetch_balance(self):
        return {"total": {"USDT": "123.45", "BTC": None}}

    async def fetch_positions(self):
        return [{"symbol": "BTC/USDT:USDT", "contracts": "0.01"}]

    async def fetch_open_orders(self, symbol=None):
        return [{"id": "demo-order-1", "symbol": symbol or "BTC/USDT"}]

    async def close(self):
        return None


@pytest.mark.asyncio
async def test_binance_adapter_switches_demo_and_reads_market_constraints():
    exchange = FakeExchange()
    adapter = BinanceSpotDemoAdapter(exchange=exchange)
    assert isinstance(adapter, ReadOnlyExchangeAdapter)
    assert not isinstance(adapter, ExchangeAdapter)
    assert exchange.switched == [("demo", True)]
    markets = await adapter.fetch_markets()
    assert markets[0]["symbol"] == "BTC/USDT"
    assert markets[0]["precision"]["amount"] == 6
    assert markets[0]["limits"]["amount"]["min"] == "0.00001"
    await adapter.close()


@pytest.mark.asyncio
async def test_private_reads_require_explicit_demo_credentials():
    adapter = BinanceSpotDemoAdapter(exchange=FakeExchange())
    with pytest.raises(PermissionError):
        await adapter.fetch_balances()


@pytest.mark.asyncio
async def test_authenticated_demo_balance_is_decimal():
    adapter = BinanceSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=FakeExchange(),
    )
    assert await adapter.fetch_balances() == {"USDT": Decimal("123.45")}


@pytest.mark.asyncio
async def test_bybit_derivatives_can_read_positions():
    adapter = BybitDerivativesDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=FakeExchange(),
    )
    rows = await adapter.fetch_positions()
    assert rows[0]["contracts"] == "0.01"


def test_okx_uses_sandbox_switch_for_simulated_trading():
    exchange = FakeExchange()
    OKXSpotDemoAdapter(exchange=exchange)
    assert exchange.switched == [("sandbox", True)]


def test_order_matrix_is_metadata_not_execution_authority():
    adapter = BinanceSpotDemoAdapter(exchange=FakeExchange())
    matrix = adapter.order_capabilities()
    assert matrix["create_order"] is True
    assert matrix["features"]["createOrder"]["market"] is True
    assert matrix["order_types"] == ("limit", "market")
    assert matrix["verified_on_demo"] is False


def test_okx_demo_credentials_require_passphrase():
    with pytest.raises(ValueError, match="passphrase"):
        OKXSpotDemoAdapter(
            credentials=DemoCredentials("demo-key", "demo-secret"),
            exchange=FakeExchange(),
        )


@pytest.mark.asyncio
async def test_public_rest_and_websocket_methods_are_delegated():
    adapter = BinanceSpotDemoAdapter(exchange=FakeExchange())
    assert (await adapter.fetch_ticker("BTC/USDT"))["last"] == "100"
    assert (await adapter.fetch_order_book("BTC/USDT"))["bids"][0][0] == 99
    assert (await adapter.fetch_ohlcv("BTC/USDT", "1m"))[0][4] == "1.5"
    assert (await adapter.watch_ticker("BTC/USDT"))["last"] == "100"
    assert (await adapter.watch_order_book("BTC/USDT"))["asks"][0][0] == 101


def test_demo_credentials_load_from_environment_without_printing(monkeypatch):
    monkeypatch.setenv("BYBIT_DEMO_API_KEY", "demo-key")
    monkeypatch.setenv("BYBIT_DEMO_API_SECRET", "demo-secret")
    credentials = DemoCredentials.from_env("BYBIT_DEMO")
    assert credentials.api_key == "demo-key"
    assert credentials.secret == "demo-secret"
    assert credentials.password is None


def test_demo_credentials_fail_when_environment_is_incomplete(monkeypatch):
    monkeypatch.delenv("BYBIT_DEMO_API_KEY", raising=False)
    monkeypatch.delenv("BYBIT_DEMO_API_SECRET", raising=False)
    with pytest.raises(ValueError, match="missing BYBIT_DEMO_API_KEY"):
        DemoCredentials.from_env("BYBIT_DEMO")



@pytest.mark.asyncio
async def test_ccxt_float_market_limits_are_normalized_before_risk_validation():
    exchange = FakeExchange()
    adapter = BinanceSpotDemoAdapter(exchange=exchange)
    market = (await adapter.fetch_markets())[0]
    constraints = MarketOrderConstraints.from_ccxt_market(market)
    assert constraints.min_amount == Decimal("0.00001")
    assert constraints.min_cost == Decimal("5")
    assert isinstance(market["limits"]["amount"]["min"], str)


def test_zero_ccxt_limit_is_not_misrepresented_as_a_valid_minimum():
    market = BinanceSpotDemoAdapter._market_record(
        "BTC/USDT",
        {
            "limits": {
                "amount": {"min": 0.0, "max": 10.0},
                "cost": {"min": 0.0, "max": 1000.0},
                "price": {"min": 0.0, "max": 100000.0},
            },
            "precision": {},
        },
    )
    constraints = MarketOrderConstraints.from_ccxt_market(market)
    assert constraints.min_amount is None
    assert constraints.min_cost is None
    assert constraints.max_amount == Decimal("10")
    assert constraints.max_cost == Decimal("1000")
