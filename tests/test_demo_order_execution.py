from datetime import datetime, timezone
from uuid import uuid4
from decimal import Decimal

import pytest

from autotrader.contracts import Side
from autotrader.engine.events import EventEnvelope, EventType
from autotrader.engine.signals import ExecutionAuthorization, SignalProposal
from autotrader.exchanges import (
    BinanceSpotDemoAdapter,
    BybitDerivativesDemoAdapter,
    BybitSpotDemoAdapter,
    DemoCredentials,
    OKXDerivativesDemoAdapter,
)
from autotrader.execution.ccxt_demo import CCXTDemoExecutionAdapter, DemoOrderSnapshot
from autotrader.execution.errors import DefinitiveDemoOrderRejection, OrderNotSubmitted
from autotrader.execution.coordinator import ExecutionCoordinator
from autotrader.execution.lifecycle import DemoOrderLifecycle
from autotrader.persistence.models import FillRecord, OrderRecord, PositionRecord
from autotrader.persistence.store import SqlAlchemyEventStore


class InsufficientFunds(Exception):
    pass


class FakeExchange:
    id = "binance"

    def __init__(self):
        self.switched = []
        self.created = []
        self.cancelled = []
        self.fetch_order_params = []
        self.open_orders = []
        self.tpsl_orders = []
        self.oco_orders = []
        self.position_settings = []
        self.margin_settings = []
        self.leverage_settings = []
        self.order_status = "open"
        self.order_filled = "0"
        self.order_average = None
        self.trades = []
        self.recent_trades = None
        self.has = {"fetchOrderTrades": True}
        self.order_error = None

    def enable_demo_trading(self, enabled):
        self.switched.append(enabled)

    def feature_value(self, symbol, method, feature):
        if method == "createOrder" and feature == "stopLoss":
            return {"triggerPriceType": {"last": True}}
        return None

    def set_sandbox_mode(self, enabled):
        self.switched.append(enabled)

    def amount_to_precision(self, symbol, amount):
        return format(Decimal(amount).quantize(Decimal("0.0001")), "f")

    def price_to_precision(self, symbol, price):
        return format(Decimal(price).quantize(Decimal("0.01")), "f")

    async def load_markets(self):
        return {
            "BTC/USDT": {
                "id": "BTCUSDT", "symbol": "BTC/USDT", "base": "BTC", "quote": "USDT",
                "type": "spot", "spot": True, "swap": False, "future": False,
                "linear": None, "inverse": None, "active": True,
                "precision": {"amount": 4, "price": 2},
                "limits": {
                    "amount": {"min": "0.0001", "max": "10"},
                    "price": {"min": "1", "max": "100000"},
                    "cost": {"min": "5", "max": "100000"},
                },
                "contractSize": None,
            }
        }

    async def create_order(self, symbol, order_type, side, amount, price, params):
        self.created.append((symbol, order_type, side, amount, price, params))
        if self.order_error is not None:
            raise self.order_error("venue rejected test order")
        return {
            "id": "demo-order-1", "clientOrderId": params.get("clientOrderId"),
            "symbol": symbol, "side": side, "type": order_type, "status": "open",
            "amount": amount, "filled": "0", "remaining": amount,
            "average": None, "cost": None, "timestamp": 1798360000000,
        }

    async def cancel_order(self, order_id, symbol, params=None):
        self.cancelled.append((order_id, symbol, params))
        self.order_status = "canceled"
        return await self.fetch_order(order_id, symbol, params)

    async def fetch_order(self, order_id, symbol, params=None):
        self.fetch_order_params.append(params)
        return {
            "id": order_id, "clientOrderId": "client-demo-id",
            "symbol": symbol, "side": "buy", "type": "market",
            "status": self.order_status, "amount": "0.1",
            "filled": self.order_filled, "remaining": str(Decimal("0.1") - Decimal(self.order_filled)),
            "average": self.order_average, "cost": None, "timestamp": 1798360000000,
        }

    async def fetch_balance(self):
        return {"total": {"USDT": "1000"}}

    async def fetch_open_orders(self, symbol=None, since=None, limit=None, params=None):
        if params and params.get("orderFilter") == "tpslOrder":
            return self.tpsl_orders
        if params and params.get("orderFilter") == "OcoOrder":
            return self.oco_orders
        return self.open_orders

    async def fetch_positions(self):
        return []

    async def fetch_my_trades(self, symbol=None, since=None, limit=None):
        return self.trades if self.recent_trades is None else self.recent_trades

    async def fetch_order_trades(self, order_id, symbol=None, since=None, limit=None):
        return [trade for trade in self.trades if trade.get("order") == order_id]

    async def close(self):
        return None


class FakeBybitDerivatives(FakeExchange):
    id = "bybit"

    async def load_markets(self):
        return {
            "BTC/USDT:USDT": {
                "id": "BTCUSDT", "symbol": "BTC/USDT:USDT", "base": "BTC", "quote": "USDT",
                "type": "swap", "spot": False, "swap": True, "future": False,
                "linear": True, "inverse": False, "active": True,
                "precision": {"amount": 0, "price": 1},
                "limits": {
                    "amount": {"min": "1", "max": "100000"},
                    "price": {"min": "1", "max": "1000000"},
                    "cost": {"min": "5", "max": "1000000"},
                },
                "contractSize": "0.001",
            }
        }

    async def set_position_mode(self, hedged, symbol):
        self.position_settings.append((hedged, symbol))

    async def set_margin_mode(self, margin_mode, symbol):
        self.margin_settings.append((margin_mode, symbol))

    async def set_leverage(self, leverage, symbol, params):
        self.leverage_settings.append((leverage, symbol, params))


def make_proposal(**changes):
    values = {
        "instrument_id": "BTC/USDT",
        "side": Side.BUY,
        "proposed_quantity": Decimal("0.1"),
        "confidence": Decimal("0.9"),
        "model_id": "unit-test",
        "feature_timestamp": datetime.now(timezone.utc),
        "rationale": "test order",
        "stop_loss_price": Decimal(90),
    }
    values.update(changes)
    return SignalProposal(**values)


def make_authorization(**changes):
    proposal = make_proposal(**changes)
    return ExecutionAuthorization.issue(
        proposal,
        proposal.proposed_quantity,
        "test-risk-v1",
        reference_price=Decimal(100),
    )



@pytest.mark.asyncio
async def test_bybit_demo_entry_attaches_both_stop_loss_and_two_r_take_profit():
    exchange = FakeExchange()
    exchange.id = "bybit"
    feature_queries = []

    def feature_value(symbol, method, feature):
        feature_queries.append((symbol, method, feature))
        if method == "createOrder" and feature == "attachedStopLossTakeProfit":
            return {"triggerPriceType": None, "price": True}
        return None

    exchange.feature_value = feature_value
    market = BybitSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    authorization = make_authorization(
        stop_loss_price=Decimal(98),
        take_profit_price=Decimal(106),
        order_type="limit",
        limit_price=Decimal(100),
        time_in_force="IOC",
    )
    await CCXTDemoExecutionAdapter(market).submit(authorization)
    order = exchange.created[0]
    assert order[1] == "limit"
    assert order[4] == "100.00"
    params = order[5]
    assert params["stopLoss"]["triggerPrice"] == "98.00"
    assert params["takeProfit"]["triggerPrice"] == "106.00"
    assert feature_queries == [("BTC/USDT", "createOrder", "attachedStopLossTakeProfit")]



@pytest.mark.asyncio
async def test_bybit_spot_attached_tpsl_fails_closed_without_combined_capability():
    exchange = FakeExchange()
    exchange.id = "bybit"
    market = BybitSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    authorization = make_authorization(
        stop_loss_price=Decimal(98),
        take_profit_price=Decimal(106),
        order_type="limit",
        limit_price=Decimal(100),
        time_in_force="IOC",
    )
    with pytest.raises(OrderNotSubmitted, match="NotImplementedError"):
        await CCXTDemoExecutionAdapter(market).submit(authorization)
    assert exchange.created == []



@pytest.mark.asyncio
async def test_bybit_spot_tpsl_child_order_links_to_durable_parent_protection(tmp_path):
    exchange = FakeExchange()
    exchange.id = "bybit"
    exchange.feature_value = lambda symbol, method, feature: (
        {"triggerPriceType": {"last": True}}
        if method == "createOrder" and feature in {"stopLoss", "takeProfit"}
        else None
    )
    market = BybitSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'bybit-protection-link.db'}")
    store.initialize()
    lifecycle = DemoOrderLifecycle(
        ExecutionCoordinator(CCXTDemoExecutionAdapter(market)),
        store,
        venue="bybit",
        account_id="demo-account",
    )
    authorization = make_authorization(
        stop_loss_price=Decimal(98),
        take_profit_price=Decimal(106),
        order_type="limit",
        limit_price=Decimal(100),
        time_in_force="IOC",
    )
    parent_order_id = await lifecycle.submit(authorization)
    parent = store.find_order(venue="bybit", venue_order_id=parent_order_id)
    store.record_fill(FillRecord(
        id="parent-fill-row",
        venue="bybit",
        venue_fill_id="parent-fill-1",
        order_id=parent.id,
        instrument_id="BTC/USDT",
        quantity=Decimal("0.1"),
        price=Decimal(100),
        fee=Decimal(0),
        occurred_at=datetime.now(timezone.utc),
    ))

    child = DemoOrderSnapshot.from_ccxt({
        "id": "tpsl-child-sl",
        "clientOrderId": "987654321",
        "symbol": "BTC/USDT",
        "side": "sell",
        "type": "market",
        "status": "open",
        "amount": "0.1",
        "filled": "0",
        "remaining": "0.1",
        "info": {"stopOrderType": "tpslOrder", "triggerPrice": "98.00"},
    })
    client_id = lifecycle._protection_client_id(child, {"BTC": "0.1"})
    assert client_id == f"protection:{authorization.proposal_id.hex}:stop_loss"

    local = lifecycle._persist_order_snapshot(child, fallback_client_id=client_id)
    assert local.venue_order_id == "tpsl-child-sl"
    assert local.client_order_id == client_id

    oco_child = DemoOrderSnapshot.from_ccxt({
        "id": "oco-child",
        "clientOrderId": "987654322",
        "symbol": "BTC/USDT",
        "side": "sell",
        "type": "market",
        "status": "open",
        "amount": "0.1",
        "filled": "0",
        "remaining": "0.1",
        "info": {
            "stopOrderType": "OcoOrder",
            "stopLoss": "98.00",
            "takeProfit": "106.00",
        },
    })
    oco_client_id = lifecycle._protection_client_id(oco_child, {"BTC": "0.1"})
    assert oco_client_id == f"protection:{authorization.proposal_id.hex}:oco"
    assert store.find_order(venue="bybit", venue_order_id=parent_order_id) is not None
    store.close()


@pytest.mark.asyncio
async def test_bybit_spot_market_entry_with_attached_protection_is_rejected():
    exchange = FakeExchange()
    exchange.id = "bybit"
    market = BybitSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    authorization = make_authorization(
        stop_loss_price=Decimal(98),
        take_profit_price=Decimal(106),
    )
    with pytest.raises(OrderNotSubmitted, match="NotImplementedError"):
        await CCXTDemoExecutionAdapter(market).submit(authorization)
    assert exchange.created == []



@pytest.mark.asyncio
async def test_bybit_spot_adapter_includes_separate_tpsl_orders_in_recovery():
    exchange = FakeExchange()
    exchange.id = "bybit"
    exchange.tpsl_orders = [{
        "id": "tpsl-1", "clientOrderId": "12345678123456781234567812345678",
        "symbol": "BTC/USDT", "side": "sell", "type": "market",
        "status": "open", "amount": "0.1", "filled": "0",
    }]
    adapter = BybitSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    exchange.oco_orders = [{
        "id": "oco-1", "clientOrderId": "12345678123456781234567812345679",
        "symbol": "BTC/USDT", "side": "sell", "type": "market",
        "status": "open", "amount": "0.1", "filled": "0",
    }]
    orders = await adapter.fetch_open_orders("BTC/USDT")
    assert {order["id"] for order in orders} == {"tpsl-1", "oco-1"}


@pytest.mark.asyncio
async def test_bybit_spot_order_lookup_acknowledges_unified_account_limit():
    exchange = FakeExchange()
    exchange.id = "bybit"
    adapter = BybitSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    snapshot = await CCXTDemoExecutionAdapter(adapter).fetch_order(
        "demo-order-1",
        "BTC/USDT",
    )
    assert snapshot.venue_order_id == "demo-order-1"
    assert exchange.fetch_order_params == [{"acknowledged": True}]


@pytest.mark.asyncio
async def test_bybit_spot_trigger_order_cancellation_uses_tpsl_filter():
    exchange = FakeExchange()
    exchange.id = "bybit"
    adapter = BybitSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    snapshot = await CCXTDemoExecutionAdapter(adapter).cancel_trigger_order(
        "tpsl-1", "BTC/USDT"
    )
    assert snapshot.venue_order_id == "tpsl-1"
    assert exchange.cancelled == [
        ("tpsl-1", "BTC/USDT", {"orderFilter": "tpslOrder"})
    ]


@pytest.mark.asyncio
async def test_demo_adapter_submits_market_order_with_decimal_safe_precision():
    exchange = FakeExchange()
    market = BinanceSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    adapter = CCXTDemoExecutionAdapter(market)
    order_id = await adapter.submit(make_authorization())
    assert order_id == "demo-order-1"
    assert exchange.switched == [True]
    assert len(exchange.created) == 1
    symbol, order_type, side, amount, price, params = exchange.created[0]
    assert (symbol, order_type, side) == ("BTC/USDT", "market", "buy")
    assert amount == "0.1000"
    assert price is None
    assert params["clientOrderId"]
    assert params["stopLoss"] == {"triggerPrice": "90.00", "type": "market"}
    assert len(params["clientOrderId"]) == 32
    await market.close()


@pytest.mark.asyncio
async def test_demo_execution_requires_explicit_private_demo_credentials():
    with pytest.raises(PermissionError, match="Demo credentials"):
        CCXTDemoExecutionAdapter(BinanceSpotDemoAdapter(exchange=FakeExchange()))


@pytest.mark.asyncio
async def test_limit_order_is_rounded_and_sent_with_time_in_force():
    exchange = FakeExchange()
    market = BinanceSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    proposal = make_proposal(
        order_type="limit",
        limit_price=Decimal("99.999"),
        time_in_force="IOC",
        post_only=True,
    )
    authorization = ExecutionAuthorization.issue(
        proposal, proposal.proposed_quantity, "risk-v1", reference_price=Decimal(100)
    )
    await CCXTDemoExecutionAdapter(market).submit(authorization)
    _, order_type, _, amount, price, params = exchange.created[0]
    assert order_type == "limit"
    assert amount == "0.1000"
    assert price == "100.00"
    assert params["timeInForce"] == "IOC"
    assert params["postOnly"] is True


@pytest.mark.asyncio
async def test_derivative_order_sets_leverage_margin_and_hedge_mode_reduce_only():
    exchange = FakeBybitDerivatives()
    market = BybitDerivativesDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    proposal = make_proposal(
        instrument_id="BTC/USDT:USDT",
        side=Side.SELL,
        proposed_quantity=Decimal(10),
        order_type="limit",
        limit_price=Decimal(1000),
        reduce_only=True,
        position_mode="hedged",
        position_side="LONG",
        leverage=Decimal(2),
        margin_mode="isolated",
    )
    authorization = ExecutionAuthorization.issue(
        proposal, proposal.proposed_quantity, "risk-v1", reference_price=Decimal(1000)
    )
    order_id = await CCXTDemoExecutionAdapter(market).submit(authorization)
    assert order_id == "demo-order-1"
    assert exchange.position_settings == [(True, "BTC/USDT:USDT")]
    assert exchange.margin_settings == [("isolated", "BTC/USDT:USDT")]
    assert exchange.leverage_settings == [(2, "BTC/USDT:USDT", {"marginMode": "isolated"})]
    params = exchange.created[0][5]
    assert params["reduceOnly"] is True
    assert params["positionIdx"] == 1
    assert params["timeInForce"] == "GTC"


@pytest.mark.asyncio
async def test_derivative_execution_rejects_inverse_contracts():
    exchange = FakeBybitDerivatives()

    async def inverse_markets():
        markets = await FakeBybitDerivatives.load_markets(exchange)
        market = markets["BTC/USDT:USDT"]
        market["linear"] = False
        market["inverse"] = True
        return markets

    exchange.load_markets = inverse_markets
    market = BybitDerivativesDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    proposal = make_proposal(
        instrument_id="BTC/USDT:USDT",
        proposed_quantity=Decimal(10),
        leverage=Decimal(2),
    )
    authorization = ExecutionAuthorization.issue(
        proposal, proposal.proposed_quantity, "risk-v1", reference_price=Decimal(1000)
    )
    with pytest.raises(OrderNotSubmitted, match="ValueError"):
        await CCXTDemoExecutionAdapter(market).submit(authorization)


@pytest.mark.asyncio
async def test_order_status_normalizes_partial_fill_without_losing_remaining_quantity():
    order = DemoOrderSnapshot.from_ccxt({
        "id": "o-1", "symbol": "BTC/USDT", "side": "buy", "type": "limit",
        "status": "open", "amount": "1", "filled": "0.4", "remaining": "0.6",
        "average": "100", "timestamp": 1798360000000,
    })
    assert order.status == "partially_filled"
    assert order.filled == Decimal("0.4")
    assert order.remaining == Decimal("0.6")
    assert order.average_price == Decimal(100)


@pytest.mark.asyncio
async def test_order_lifecycle_persists_partial_fills_idempotently(tmp_path):
    exchange = FakeExchange()
    market = BinanceSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    execution = ExecutionCoordinator(CCXTDemoExecutionAdapter(market))
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'orders.db'}")
    store.initialize()
    lifecycle = DemoOrderLifecycle(
        execution,
        store,
        venue="binance",
        account_id="demo-account",
    )
    authorization = make_authorization()
    venue_order_id = await lifecycle.submit(authorization)
    assert venue_order_id == "demo-order-1"
    assert store.list_orders()[0].status == "open"

    exchange.order_filled = "0.04"
    exchange.order_average = "99"
    exchange.trades = [{
        "id": "fill-1", "order": "demo-order-1", "symbol": "BTC/USDT",
        "side": "buy", "amount": "0.04", "price": "99", "cost": "3.96",
        "fee": {"cost": "0.001"}, "timestamp": 1798360000000,
    }]
    snapshot = await lifecycle.refresh_order(venue_order_id, "BTC/USDT")
    assert snapshot.status == "partially_filled"
    order = store.list_orders()[0]
    assert order.status == "partially_filled"
    assert order.filled_quantity == Decimal("0.04")
    assert order.average_price == Decimal(99)
    assert len(store.list_fills()) == 1

    await lifecycle.refresh_order(venue_order_id, "BTC/USDT")
    assert len(store.list_fills()) == 1

    exchange.order_status = "canceled"
    canceled = await lifecycle.cancel_order(venue_order_id, "BTC/USDT")
    assert canceled.status == "canceled"
    assert canceled.filled == Decimal("0.04")
    assert store.list_orders()[0].status == "canceled"
    store.close()



@pytest.mark.asyncio
async def test_refresh_order_uses_order_scoped_history_when_recent_trade_page_is_full(tmp_path):
    exchange = FakeExchange()
    market = BinanceSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'order-scoped-fills.db'}")
    store.initialize()
    lifecycle = DemoOrderLifecycle(
        ExecutionCoordinator(CCXTDemoExecutionAdapter(market)),
        store,
        venue="binance",
        account_id="demo-account",
    )
    authorization = make_authorization()
    venue_order_id = await lifecycle.submit(authorization)
    old_fill = {
        "id": "old-order-fill", "order": venue_order_id, "symbol": "BTC/USDT",
        "side": "buy", "amount": "0.04", "price": "99", "cost": "3.96",
        "fee": {"cost": "0.001"}, "timestamp": 1798360000000,
    }
    exchange.trades = [old_fill]
    exchange.recent_trades = [
        {
            "id": f"newer-{index}", "order": "other-order", "symbol": "BTC/USDT",
            "side": "buy", "amount": "0.001", "price": "100",
            "fee": {"cost": "0"}, "timestamp": 1798360001000 + index,
        }
        for index in range(1000)
    ]
    exchange.order_filled = "0.04"
    exchange.order_average = "99"

    snapshot = await lifecycle.refresh_order(venue_order_id, "BTC/USDT")
    assert snapshot.filled == Decimal("0.04")
    fills = store.list_fills(venue="binance")
    assert len(fills) == 1
    assert fills[0].venue_fill_id == "old-order-fill"
    assert fills[0].fee == Decimal("0.001")
    store.close()


@pytest.mark.asyncio
async def test_definitive_venue_rejection_is_not_reported_as_unknown():
    exchange = FakeExchange()
    exchange.order_error = InsufficientFunds
    market = BinanceSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    adapter = CCXTDemoExecutionAdapter(market)
    with pytest.raises(DefinitiveDemoOrderRejection, match="InsufficientFunds"):
        await adapter.submit(make_authorization())


@pytest.mark.asyncio
async def test_pre_submit_precision_failure_is_typed_as_not_submitted():
    exchange = FakeExchange()

    def zero_amount(symbol, amount):
        return "0.0000"

    exchange.amount_to_precision = zero_amount
    market = BinanceSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    with pytest.raises(OrderNotSubmitted, match="ValueError"):
        await CCXTDemoExecutionAdapter(market).submit(make_authorization())


@pytest.mark.asyncio
async def test_reconciliation_does_not_claim_complete_historical_coverage():
    exchange = FakeExchange()
    market = BinanceSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    report = await CCXTDemoExecutionAdapter(market).reconcile()
    assert report["complete"] is False
    assert report["history_complete"] is False
    assert report["scope"] == "balances_open_orders_recent_fills_and_current_positions"


def test_signal_order_parameters_require_consistent_limit_and_position_modes():
    with pytest.raises(ValueError, match="limit orders require"):
        make_proposal(order_type="limit")
    with pytest.raises(ValueError, match="hedged position mode requires"):
        make_proposal(position_mode="hedged")
    with pytest.raises(ValueError, match="one-way position mode requires"):
        make_proposal(position_side="LONG")



@pytest.mark.asyncio
async def test_reconciliation_persists_external_fill_without_claiming_complete_history(tmp_path):
    exchange = FakeExchange()
    exchange.trades = [{
        "id": "external-fill-1", "order": "external-order-1", "symbol": "BTC/USDT",
        "side": "buy", "amount": "0.02", "price": "101", "cost": "2.02",
        "fee": {"cost": "0.001"}, "timestamp": 1798360000000,
    }]
    market = BinanceSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    execution = ExecutionCoordinator(CCXTDemoExecutionAdapter(market))
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'reconcile.db'}")
    store.initialize()
    lifecycle = DemoOrderLifecycle(
        execution,
        store,
        venue="binance",
        account_id="demo-account",
    )
    report = await lifecycle.reconcile()
    assert report["complete"] is False
    balance_events = store.read_after(event_type="portfolio.account_balance_snapshot")
    assert len(balance_events) == 1
    assert balance_events[0].payload["balances"]["USDT"] == "1000"
    orders = store.list_orders()
    assert len(orders) == 1
    assert orders[0].venue_order_id == "external-order-1"
    assert orders[0].status == "external_fills_only"
    assert orders[0].filled_quantity == Decimal("0.02")
    assert len(store.list_fills()) == 1
    await lifecycle.reconcile()
    assert len(store.list_fills()) == 1
    assert store.list_orders()[0].filled_quantity == Decimal("0.02")
    exchange.trades.append({
        "id": "external-fill-2", "order": "external-order-1", "symbol": "BTC/USDT",
        "side": "buy", "amount": "0.03", "price": "103", "cost": "3.09",
        "fee": {"cost": "0.001"}, "timestamp": 1798360001000,
    })
    await lifecycle.reconcile()
    assert len(store.list_fills()) == 2
    assert store.list_orders()[0].filled_quantity == Decimal("0.05")
    store.close()



class FakeOKXDerivatives(FakeBybitDerivatives):
    id = "okx"


@pytest.mark.asyncio
async def test_okx_demo_hedged_short_position_parameters_are_mapped():
    exchange = FakeOKXDerivatives()
    market = OKXDerivativesDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret", "demo-passphrase"),
        exchange=exchange,
    )
    proposal = make_proposal(
        instrument_id="BTC/USDT:USDT",
        side=Side.BUY,
        proposed_quantity=Decimal(10),
        order_type="limit",
        limit_price=Decimal(1000),
        reduce_only=True,
        position_mode="hedged",
        position_side="SHORT",
        leverage=Decimal(2),
        margin_mode="cross",
    )
    authorization = ExecutionAuthorization.issue(
        proposal, proposal.proposed_quantity, "risk-v1", reference_price=Decimal(1000)
    )
    await CCXTDemoExecutionAdapter(market).submit(authorization)
    assert exchange.switched == [True]
    params = exchange.created[0][5]
    assert params["reduceOnly"] is True
    assert params["posSide"] == "short"
    assert params["clientOrderId"]



@pytest.mark.asyncio
async def test_durable_demo_lifecycle_can_be_wired_directly_into_trading_pipeline(tmp_path):
    from autotrader.engine.pipeline import TradingPipeline
    from autotrader.engine.risk_gate import IndependentRiskGate
    from autotrader.engine.event_bus import EventBus

    exchange = FakeExchange()
    market = BinanceSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    adapter = CCXTDemoExecutionAdapter(market)

    async def complete_initial_reconciliation():
        return {
            "complete": True,
            "history_complete": True,
            "open_orders": (),
            "positions": (),
            "recent_fills": (),
        }

    adapter.reconcile = complete_initial_reconciliation
    coordinator = ExecutionCoordinator(adapter)
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'pipeline.db'}")
    store.initialize()
    lifecycle = DemoOrderLifecycle(
        coordinator,
        store,
        venue="binance",
        account_id="demo-account",
    )

    class Strategy:
        async def propose(self, market_snapshot):
            return [make_proposal()]

    bus = EventBus(maxsize=10)
    pipeline = TradingPipeline(
        strategy=Strategy(),
        risk_gate=IndependentRiskGate(
            lambda signal, state: (True, signal.proposed_quantity, "approved"),
            policy_version="test-risk-v1",
        ),
        execution=lifecycle,
        events=bus,
        event_store=store,
    )
    await pipeline.reconcile()
    outcomes = await pipeline.process_snapshot(
        {"last": 100},
        {"mark_price": Decimal(100), "equity": Decimal(1000)},
    )
    assert outcomes[0].approved
    assert outcomes[0].venue_order_id == "demo-order-1"
    assert len(store.list_orders(venue="binance")) == 1
    assert store.list_orders(venue="binance")[0].status == "open"
    bus.close()
    store.close()



def test_all_persisted_financial_decimals_round_trip_exactly_on_sqlite(tmp_path):
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'exact-decimals.db'}")
    store.initialize()
    now = datetime.now(timezone.utc)

    fill = FillRecord(
        id="fill-precision",
        venue="bybit",
        venue_fill_id="venue-fill-precision",
        order_id="order-precision",
        instrument_id="BTC/USDT",
        quantity=Decimal("0.0000000137"),
        price=Decimal("12345.67890123456789"),
        fee=Decimal("0.0000000137"),
        occurred_at=now,
    )
    assert store.record_fill(fill) is True
    persisted_fill = store.list_fills()[0]
    assert persisted_fill.quantity == Decimal("0.0000000137")
    assert persisted_fill.price == Decimal("12345.67890123456789")
    assert persisted_fill.fee == Decimal("0.0000000137")

    position = PositionRecord(
        id="position-precision",
        venue="bybit",
        account_id="demo-account",
        instrument_id="BTC/USDT",
        market_type="spot",
        side="long",
        quantity=Decimal("0.0000000137"),
        entry_price=Decimal("12345.67890123456789"),
        mark_price=Decimal("12345.67890123456789"),
        leverage=Decimal("1.0001"),
    )
    store.upsert_position(position)
    persisted_position = store.list_positions()[0]
    assert persisted_position.quantity == Decimal("0.0000000137")
    assert persisted_position.entry_price == Decimal("12345.67890123456789")
    assert persisted_position.mark_price == Decimal("12345.67890123456789")
    assert persisted_position.leverage == Decimal("1.0001")
    store.close()



@pytest.mark.asyncio
async def test_new_long_exposure_requires_attached_stop_loss_support():
    exchange = FakeExchange()
    exchange.feature_value = lambda symbol, method, feature: None
    market = BinanceSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    with pytest.raises(OrderNotSubmitted, match="NotImplementedError"):
        await CCXTDemoExecutionAdapter(market).submit(make_authorization())
    assert exchange.created == []


@pytest.mark.asyncio
async def test_new_long_exposure_without_stop_loss_is_rejected_before_submission():
    exchange = FakeExchange()
    market = BinanceSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    authorization = make_authorization(stop_loss_price=None)
    with pytest.raises(OrderNotSubmitted, match="ValueError"):
        await CCXTDemoExecutionAdapter(market).submit(authorization)
    assert exchange.created == []


@pytest.mark.asyncio
async def test_reconciliation_updates_known_order_fill_totals_when_order_is_not_open(tmp_path):
    exchange = FakeExchange()
    market = BinanceSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    execution = ExecutionCoordinator(CCXTDemoExecutionAdapter(market))
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'known-order-reconcile.db'}")
    store.initialize()
    lifecycle = DemoOrderLifecycle(
        execution,
        store,
        venue="binance",
        account_id="demo-account",
    )
    venue_order_id = await lifecycle.submit(make_authorization())
    assert store.list_orders()[0].filled_quantity == Decimal(0)

    # The venue no longer lists this order as open, but reconciliation still
    # returns its recent fills. The local order aggregate must not stay stale.
    exchange.trades = [{
        "id": "known-order-fill-1", "order": venue_order_id, "symbol": "BTC/USDT",
        "side": "buy", "amount": "0.04", "price": "99", "cost": "3.96",
        "fee": {"cost": "0.001"}, "timestamp": 1798360000000,
    }]
    report = await lifecycle.reconcile()
    assert report["complete"] is False
    order = store.list_orders()[0]
    assert order.status == "partially_filled"
    assert order.quantity == Decimal("0.1")
    assert order.filled_quantity == Decimal("0.04")
    assert order.average_price == Decimal(99)
    assert len(store.list_fills()) == 1

    # Repeated reconciliation is idempotent and keeps the same aggregate.
    await lifecycle.reconcile()
    order = store.list_orders()[0]
    assert order.filled_quantity == Decimal("0.04")
    assert order.average_price == Decimal(99)
    assert len(store.list_fills()) == 1
    store.close()


@pytest.mark.asyncio
async def test_limit_long_stop_loss_above_current_market_reference_is_rejected():
    exchange = FakeExchange()
    market = BinanceSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    authorization = make_authorization(
        order_type="limit",
        limit_price=Decimal(110),
        stop_loss_price=Decimal(105),
    )
    with pytest.raises(OrderNotSubmitted) as error:
        await CCXTDemoExecutionAdapter(market).submit(authorization)
    assert "long stop-loss must remain below both" in str(error.value.__cause__)
    assert exchange.created == []


@pytest.mark.asyncio
async def test_refresh_order_uses_trade_fills_when_order_snapshot_is_stale(tmp_path):
    exchange = FakeExchange()
    market = BinanceSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    execution = ExecutionCoordinator(CCXTDemoExecutionAdapter(market))
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'stale-order-snapshot.db'}")
    store.initialize()
    lifecycle = DemoOrderLifecycle(
        execution,
        store,
        venue="binance",
        account_id="demo-account",
    )
    venue_order_id = await lifecycle.submit(make_authorization())

    # The order endpoint still reports zero fills, while the trade endpoint
    # already exposes the partial execution.
    exchange.order_filled = "0"
    exchange.order_average = None
    exchange.trades = [{
        "id": "stale-snapshot-fill-1", "order": venue_order_id, "symbol": "BTC/USDT",
        "side": "buy", "amount": "0.04", "price": "99", "cost": "3.96",
        "fee": {"cost": "0.001"}, "timestamp": 1798360000000,
    }]
    snapshot = await lifecycle.refresh_order(venue_order_id, "BTC/USDT")

    assert snapshot.status == "partially_filled"
    assert snapshot.filled == Decimal("0.04")
    assert snapshot.remaining == Decimal("0.06")
    assert snapshot.average_price == Decimal(99)
    order = store.list_orders()[0]
    assert order.status == "partially_filled"
    assert order.filled_quantity == Decimal("0.04")
    assert order.average_price == Decimal(99)
    assert len(store.list_fills()) == 1

    # A repeated refresh is idempotent and keeps the trade-derived aggregate.
    snapshot = await lifecycle.refresh_order(venue_order_id, "BTC/USDT")
    assert snapshot.filled == Decimal("0.04")
    assert len(store.list_fills()) == 1
    store.close()


@pytest.mark.parametrize(
    ("amount", "price"),
    [("0", "99"), ("-0.01", "99"), ("0.01", "0"), ("0.01", "-99")],
)
@pytest.mark.asyncio
async def test_refresh_order_rejects_non_positive_fill_values(amount, price, tmp_path):
    exchange = FakeExchange()
    market = BinanceSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    execution = ExecutionCoordinator(CCXTDemoExecutionAdapter(market))
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'invalid-fill.db'}")
    store.initialize()
    lifecycle = DemoOrderLifecycle(
        execution,
        store,
        venue="binance",
        account_id="demo-account",
    )
    venue_order_id = await lifecycle.submit(make_authorization())
    exchange.trades = [{
        "id": "invalid-fill", "order": venue_order_id, "symbol": "BTC/USDT",
        "side": "buy", "amount": amount, "price": price, "cost": None,
        "fee": {"cost": "0"}, "timestamp": 1798360000000,
    }]

    with pytest.raises(ValueError, match="trade amount and price must be greater than zero"):
        await lifecycle.refresh_order(venue_order_id, "BTC/USDT")
    assert store.list_fills() == []
    store.close()


@pytest.mark.asyncio
async def test_lifecycle_blocks_resubmitting_persisted_proposal_after_restart(tmp_path):
    exchange = FakeExchange()
    market = BinanceSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    store = SqlAlchemyEventStore("sqlite:///" + str(tmp_path / "restart-idempotency.db"))
    store.initialize()
    authorization = make_authorization()

    first_lifecycle = DemoOrderLifecycle(
        ExecutionCoordinator(CCXTDemoExecutionAdapter(market)),
        store,
        venue="binance",
        account_id="demo-account",
    )
    assert await first_lifecycle.submit(authorization) == "demo-order-1"
    assert len(exchange.created) == 1

    # A new coordinator simulates process restart and has no in-memory reservation.
    restarted_lifecycle = DemoOrderLifecycle(
        ExecutionCoordinator(CCXTDemoExecutionAdapter(market)),
        store,
        venue="binance",
        account_id="demo-account",
    )
    with pytest.raises(ValueError, match="persisted venue order"):
        await restarted_lifecycle.submit(authorization)
    assert len(exchange.created) == 1
    store.close()



@pytest.mark.asyncio
async def test_submit_timeout_keeps_durable_intent_and_prevents_duplicate_retry(tmp_path):
    exchange = FakeExchange()
    exchange.order_error = TimeoutError
    market = BinanceSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'submit-intent.db'}")
    store.initialize()
    lifecycle = DemoOrderLifecycle(
        ExecutionCoordinator(CCXTDemoExecutionAdapter(market)),
        store,
        venue="binance",
        account_id="demo-account",
    )
    authorization = make_authorization()

    # Simulate the ambiguous case: the venue call was reached, but its
    # acknowledgement timed out. The pre-submit intent must survive.
    with pytest.raises(TimeoutError):
        await lifecycle.submit(authorization)
    persisted = store.find_order(
        venue="binance",
        client_order_id=authorization.proposal_id.hex,
    )
    assert persisted is not None
    assert persisted.status == "submitting"
    assert persisted.venue_order_id is None
    assert len(exchange.created) == 1

    # A retry after restart must reconcile the unknown outcome, not resubmit.
    with pytest.raises(ValueError, match="reconcile it instead of resubmitting"):
        await lifecycle.submit(authorization)
    assert len(exchange.created) == 1
    store.close()


@pytest.mark.asyncio
async def test_lifecycle_persists_definitive_venue_rejection_instead_of_stale_intent(tmp_path):
    exchange = FakeExchange()
    exchange.order_error = InsufficientFunds
    market = BinanceSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'definitive-rejection.db'}")
    store.initialize()
    execution = ExecutionCoordinator(CCXTDemoExecutionAdapter(market))
    lifecycle = DemoOrderLifecycle(
        execution,
        store,
        venue="binance",
        account_id="demo-account",
    )
    authorization = make_authorization()

    with pytest.raises(DefinitiveDemoOrderRejection):
        await lifecycle.submit(authorization)

    persisted = store.find_order(
        venue="binance",
        client_order_id=authorization.proposal_id.hex,
    )
    assert persisted is not None
    assert persisted.status == "rejected"
    assert persisted.venue_order_id is None
    assert len(exchange.created) == 1
    store.close()


@pytest.mark.asyncio
async def test_lifecycle_persists_local_not_submitted_outcome(tmp_path):
    exchange = FakeExchange()
    exchange.amount_to_precision = lambda symbol, amount: "0.0000"
    market = BinanceSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'not-submitted.db'}")
    store.initialize()
    lifecycle = DemoOrderLifecycle(
        ExecutionCoordinator(CCXTDemoExecutionAdapter(market)),
        store,
        venue="binance",
        account_id="demo-account",
    )
    authorization = make_authorization()

    with pytest.raises(OrderNotSubmitted):
        await lifecycle.submit(authorization)

    persisted = store.find_order(
        venue="binance",
        client_order_id=authorization.proposal_id.hex,
    )
    assert persisted is not None
    assert persisted.status == "not_submitted"
    assert persisted.venue_order_id is None
    assert exchange.created == []
    store.close()


@pytest.mark.asyncio
async def test_external_fill_record_is_relinked_only_with_matching_order_ack(tmp_path):
    exchange = FakeExchange()
    exchange.id = "bybit"
    market = BybitSpotDemoAdapter(
        credentials=DemoCredentials("demo-key", "demo-secret"),
        exchange=exchange,
    )
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'external-order-relink.db'}")
    store.initialize()
    lifecycle = DemoOrderLifecycle(
        ExecutionCoordinator(CCXTDemoExecutionAdapter(market)),
        store,
        venue="bybit",
        account_id="demo-account",
    )
    proposal_id = uuid4()
    venue_order_id = "venue-external-fill"
    external = store.upsert_order(OrderRecord(
        id="external-fill-row",
        venue="bybit",
        venue_order_id=venue_order_id,
        client_order_id=proposal_id.hex,
        instrument_id="BTC/USDT",
        side="sell",
        order_type="market",
        status="external_fills_only",
        quantity=Decimal("0.01"),
        filled_quantity=Decimal("0.01"),
        average_price=Decimal(50000),
        updated_at=datetime.now(timezone.utc),
    ))
    snapshot = DemoOrderSnapshot.from_ccxt({
        "id": venue_order_id,
        "clientOrderId": str(proposal_id),
        "symbol": "BTC/USDT",
        "side": "sell",
        "type": "market",
        "status": "closed",
        "amount": "0.01",
        "filled": "0.01",
        "remaining": "0",
        "average": "50000",
        "timestamp": 1798360000000,
    })

    # A UUID-looking exchange client ID is not enough to claim bot ownership.
    still_external = lifecycle._persist_order_snapshot(snapshot)
    assert still_external.client_order_id == f"external:{venue_order_id}"

    store.append(EventEnvelope(
        EventType.ORDER_ACKNOWLEDGED,
        "execution",
        {"proposal_id": str(proposal_id), "venue_order_id": venue_order_id},
        venue="bybit",
        instrument_id="BTC/USDT",
    ))
    linked = lifecycle._persist_order_snapshot(snapshot)
    assert linked.id == external.id
    assert linked.client_order_id == proposal_id.hex
    assert linked.status == "closed"
    store.close()
