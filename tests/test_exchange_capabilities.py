from __future__ import annotations

import pytest

from autotrader.exchange_capabilities import (
    TradingEnvironment,
    create_test_client,
    inspect_capabilities,
)


class FakeExchange:
    def __init__(self, config):
        self.config = config
        self.sandbox = False
        self.demo = False
        self.closed = False
        self.has = {
            "fetchOHLCV": True,
            "createOrder": True,
            "cancelOrder": "emulated",
            "watchOrders": False,
        }
        self.features = {
            "spot": {
                "createOrder": {
                    "triggerPrice": True,
                    "stopLoss": True,
                    "takeProfit": False,
                }
            },
            "swap": {
                "linear": {"createOrder": {"triggerPrice": True}},
                "inverse": {"createOrder": {"triggerPrice": False}},
            },
        }

    def set_sandbox_mode(self, enabled):
        self.sandbox = enabled

    def enable_demo_trading(self, enabled):
        self.demo = enabled

    def close(self):
        self.closed = True


def test_testnet_mode_is_set_immediately_after_client_creation():
    def factory(config):
        exchange = FakeExchange(config)
        return exchange

    exchange = create_test_client(
        "fake", environment=TradingEnvironment.TESTNET, exchange_factory=factory
    )
    assert exchange.sandbox is True
    assert exchange.demo is False
    assert exchange.config["options"]["defaultType"] == "spot"


def test_demo_mode_uses_distinct_demo_switch():
    exchange = create_test_client(
        "fake",
        environment=TradingEnvironment.DEMO,
        exchange_factory=FakeExchange,
    )
    assert exchange.demo is True
    assert exchange.sandbox is False


def test_live_mode_is_not_a_supported_environment():
    with pytest.raises(TypeError):
        create_test_client(
            "fake", environment="live", exchange_factory=FakeExchange
        )


def test_public_client_rejects_credentials():
    with pytest.raises(ValueError, match="credentials"):
        create_test_client(
            "fake",
            exchange_config={"apiKey": "must-not-be-here"},
            exchange_factory=FakeExchange,
        )


def test_missing_demo_switch_fails_closed_and_closes_client():
    class TestnetOnly:
        closed = False

        def close(self):
            self.closed = True

    instances = []

    def factory(config):
        instance = TestnetOnly()
        instances.append(instance)
        return instance

    with pytest.raises(NotImplementedError):
        create_test_client(
            "fake", environment=TradingEnvironment.DEMO, exchange_factory=factory
        )
    assert instances[0].closed is True


def test_capability_snapshot_preserves_ccxt_support_markers():
    exchange = FakeExchange({})
    snapshot = inspect_capabilities(
        exchange,
        exchange_id="fake",
        market_type="spot",
        environment=TradingEnvironment.DEMO,
    )
    assert snapshot.supports("fetchOHLCV") is True
    assert snapshot.supports("cancelOrder") == "emulated"
    assert snapshot.supports("watchOrders") is False
    assert snapshot.create_order_features == {
        "createOrder": {
            "triggerPrice": True,
            "stopLoss": True,
            "takeProfit": False,
        }
    }


def test_derivative_capability_snapshot_keeps_linear_and_inverse_separate():
    snapshot = inspect_capabilities(
        FakeExchange({}),
        exchange_id="fake",
        market_type="swap",
        environment=TradingEnvironment.TESTNET,
    )
    assert snapshot.create_order_features == {
        "linear": {"createOrder": {"triggerPrice": True}},
        "inverse": {"createOrder": {"triggerPrice": False}},
    }



def test_failed_demo_setup_preserves_original_error_if_close_fails():
    class BrokenDemo:
        def __init__(self, config):
            self.config = config

        def enable_demo_trading(self, enabled):
            raise RuntimeError("demo setup failed")

        def close(self):
            raise RuntimeError("close failed")

    with pytest.raises(RuntimeError, match="demo setup failed"):
        create_test_client(
            "fake", environment=TradingEnvironment.DEMO, exchange_factory=BrokenDemo
        )
