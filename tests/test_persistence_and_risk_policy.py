from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest

from autotrader.contracts import Side
from autotrader.engine.events import EventEnvelope, EventType
from autotrader.engine.risk_gate import IndependentRiskGate
from autotrader.engine.signals import SignalProposal
from autotrader.persistence.models import FillRecord, OrderRecord, PositionRecord
from autotrader.persistence.store import SqlAlchemyEventStore
from autotrader.risk_policy import AccountRiskSnapshot, PortfolioRiskLimits, PortfolioRiskPolicy


def proposal(
    side=Side.BUY,
    qty="0.001",
    stop_loss_price=Decimal(49000),
    **order_parameters,
):
    return SignalProposal(
        "BTC/USDT", side, Decimal(qty), Decimal("0.8"), "candidate-1",
        datetime.now(timezone.utc), "test proposal",
        stop_loss_price=stop_loss_price,
        **order_parameters,
    )


def snapshot(**changes):
    values = {"instrument_id": "BTC/USDT", "equity": Decimal(10000), "available_margin": Decimal(5000),
              "gross_exposure": Decimal(0), "current_instrument_exposure": Decimal(0),
              "current_instrument_quantity": Decimal(0), "open_positions": 0,
              "leverage": Decimal(1), "daily_start_equity": Decimal(10000),
              "peak_equity": Decimal(10000), "mark_price": Decimal(50000),
              "contract_multiplier": Decimal(1), "market_data_at": datetime.now(timezone.utc),
              "account_state_at": datetime.now(timezone.utc),
              }
    values.update(changes)
    return AccountRiskSnapshot(**values)


def test_event_store_is_durable_and_idempotent(tmp_path):
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'events.db'}")
    store.initialize()
    event = EventEnvelope(EventType.SIGNAL_PROPOSED, "test", {"x": 1})
    assert store.append(event) is True
    assert store.append(event) is False
    assert len(store.read_after()) == 1


def test_transactional_order_fill_position_repository(tmp_path):
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'state.db'}")
    store.initialize()
    now = datetime.now(timezone.utc)
    order = OrderRecord(id=str(uuid4()), venue="bybit", venue_order_id="v-1",
                        client_order_id="c-1", instrument_id="BTC/USDT", side="buy",
                        order_type="limit", status="open", quantity=Decimal("0.1"))
    store.upsert_order(order)
    updated = OrderRecord(id=str(uuid4()), venue="bybit", venue_order_id="v-1",
                          client_order_id="c-1", instrument_id="BTC/USDT", side="buy",
                          order_type="limit", status="filled", quantity=Decimal("0.1"),
                          filled_quantity=Decimal("0.1"), updated_at=now)
    store.upsert_order(updated)
    assert store.list_orders()[0].status == "filled"
    fill = FillRecord(id=str(uuid4()), venue="bybit", venue_fill_id="fill-1",
                      order_id=order.id, instrument_id="BTC/USDT", quantity=Decimal("0.1"),
                      price=Decimal(50000), occurred_at=now)
    assert store.record_fill(fill)
    assert not store.record_fill(FillRecord(
        id=str(uuid4()), venue="bybit", venue_fill_id="fill-1", order_id=order.id,
        instrument_id="BTC/USDT", quantity=Decimal("0.1"), price=Decimal(50000),
        occurred_at=now))
    position = PositionRecord(id=str(uuid4()), venue="bybit", account_id="demo-1",
                              instrument_id="BTC/USDT", market_type="spot", side="long",
                              quantity=Decimal("0.1"), entry_price=Decimal(50000),
                              mark_price=Decimal(50000), leverage=Decimal(1))
    store.upsert_position(position)
    assert len(store.list_positions()) == 1
    short_position = PositionRecord(
        id=str(uuid4()), venue="bybit", account_id="demo-1",
        instrument_id="BTC/USDT", market_type="swap", side="short",
        quantity=Decimal("0.05"), entry_price=Decimal(50000),
        mark_price=Decimal(50000), leverage=Decimal(2),
    )
    store.upsert_position(short_position)
    assert {item.side for item in store.list_positions()} == {"long", "short"}
    assert store.delete_position(
        venue="bybit", account_id="demo-1", instrument_id="BTC/USDT", side="long"
    )
    remaining = store.list_positions()
    assert len(remaining) == 1 and remaining[0].side == "short"
    assert store.delete_position(
        venue="bybit", account_id="demo-1", instrument_id="BTC/USDT", side="short"
    )
    assert store.list_positions() == []


def test_risk_policy_approves_within_caps():
    decision = PortfolioRiskPolicy(PortfolioRiskLimits()).evaluate(proposal(), snapshot())
    assert decision.allowed


def test_risk_policy_rejects_live_mode_and_emergency_stop():
    policy = PortfolioRiskPolicy(PortfolioRiskLimits())
    assert not policy.evaluate(proposal(), snapshot(account_mode="live")).allowed
    assert not policy.evaluate(proposal(), snapshot(emergency_stop=True)).allowed


def test_risk_policy_enforces_exposure_and_daily_loss():
    policy = PortfolioRiskPolicy(PortfolioRiskLimits())
    assert not policy.evaluate(proposal(Side.BUY, "1"), snapshot()).allowed
    loss = snapshot(equity=Decimal(9600))
    assert not policy.evaluate(proposal(), loss).allowed
    assert policy.evaluate(proposal(Side.SELL), snapshot(
        equity=Decimal(9600), current_instrument_quantity=Decimal("0.1"),
        open_positions=1, gross_exposure=Decimal(5000),
        current_instrument_exposure=Decimal(5000))).allowed


def test_policy_requires_stop_and_enforces_position_risk():
    limits = PortfolioRiskLimits(max_position_risk_fraction=Decimal("0.0001"))
    policy = PortfolioRiskPolicy(limits)
    assert not policy.evaluate(proposal(stop_loss_price=None), snapshot()).allowed
    assert not policy.evaluate(proposal(qty="0.0015"), snapshot()).allowed


def test_risk_gate_uses_concrete_portfolio_policy():
    from autotrader.engine.risk_gate import IndependentRiskGate
    gate = IndependentRiskGate.from_portfolio_policy(PortfolioRiskPolicy(PortfolioRiskLimits()))
    market = {
        "symbol": "BTC/USDT", "type": "spot", "spot": True, "active": True,
        "limits": {
            "amount": {"min": "0.0001", "max": "1"},
            "price": {"min": "1", "max": "100000"},
            "cost": {"min": "5", "max": "1000"},
        },
    }
    assert gate.authorize(proposal(), snapshot(market_metadata=market)).approved
    assert not gate.authorize(proposal(), snapshot(account_mode="live", market_metadata=market)).approved


def test_pretrade_gate_fails_closed_without_market_metadata():
    gate = IndependentRiskGate.from_portfolio_policy(PortfolioRiskPolicy(PortfolioRiskLimits()))
    result = gate.authorize(proposal(), snapshot())
    assert not result.approved
    assert "market metadata is missing" in result.reason


@pytest.mark.parametrize(
    "market, expected",
    [
        (
            {"symbol": "BTC/USDT", "type": "spot", "spot": True, "active": False,
             "limits": {"amount": {"min": "0.0001"}, "cost": {"min": "5"}}},
            "inactive",
        ),
        (
            {"symbol": "BTC/USDT", "type": "spot", "spot": True, "active": True,
             "limits": {"amount": {"min": "0.01"}, "cost": {"min": "5"}}},
            "amount_below_minimum",
        ),
        (
            {"symbol": "BTC/USDT", "type": "spot", "spot": True, "active": True,
             "limits": {"amount": {"min": "0.0001"},
                        "price": {"max": "40000"}, "cost": {"min": "5"}}},
            "price_above_maximum",
        ),
    ],
)
def test_pretrade_gate_enforces_exchange_market_limits(market, expected):
    gate = IndependentRiskGate.from_portfolio_policy(PortfolioRiskPolicy(PortfolioRiskLimits()))
    result = gate.authorize(proposal(), snapshot(market_metadata=market))
    assert not result.approved
    assert expected in result.reason


def test_pretrade_gate_supports_linear_contract_multiplier():
    gate = IndependentRiskGate.from_portfolio_policy(PortfolioRiskPolicy(PortfolioRiskLimits()))
    market = {
        "symbol": "BTC/USDT", "type": "swap", "swap": True, "linear": True, "inverse": False,
        "active": True, "contractSize": "0.001",
        "limits": {
            "amount": {"min": "1", "max": "100"},
            "price": {"min": "1", "max": "100000"},
            "cost": {"min": "5", "max": "1000"},
        },
    }
    signal = proposal(qty="1", stop_loss_price=Decimal(49000), leverage=Decimal(2))
    state = snapshot(
        contract_multiplier=Decimal("0.001"),
        market_metadata=market,
    )
    assert gate.authorize(signal, state).approved


def test_pretrade_gate_rejects_inverse_contract_until_inverse_notional_model_exists():
    gate = IndependentRiskGate.from_portfolio_policy(PortfolioRiskPolicy(PortfolioRiskLimits()))
    market = {
        "symbol": "BTC/USDT", "type": "swap", "swap": True, "linear": False, "inverse": True,
        "active": True, "contractSize": "100",
        "limits": {"amount": {"min": "1"}, "cost": {"min": "5"}},
    }
    result = gate.authorize(proposal(leverage=Decimal(2)), snapshot(market_metadata=market))
    assert not result.approved
    assert "inverse" in result.reason


def test_signal_rejects_untyped_side():
    with pytest.raises(ValueError, match="side"):
        SignalProposal("BTC/USDT", "sell", Decimal("0.1"), Decimal("0.5"),
                       "m1", datetime.now(timezone.utc), "bad side")



def test_risk_policy_rejects_stale_signal_features():
    stale_proposal = SignalProposal(
        "BTC/USDT", Side.BUY, Decimal("0.001"), Decimal("0.8"), "candidate-1",
        datetime.now(timezone.utc) - timedelta(seconds=11), "stale test proposal",
        stop_loss_price=Decimal(49000),
    )
    decision = PortfolioRiskPolicy(PortfolioRiskLimits()).evaluate(stale_proposal, snapshot())
    assert not decision.allowed
    assert "signal features are stale" in decision.reason



def test_risk_policy_rejects_stale_account_state():
    stale_snapshot = snapshot(account_state_at=datetime.now(timezone.utc) - timedelta(seconds=6))
    decision = PortfolioRiskPolicy(PortfolioRiskLimits()).evaluate(proposal(), stale_snapshot)
    assert not decision.allowed
    assert "account risk snapshot is stale" in decision.reason



def test_execution_authorization_carries_the_proposal_stop_loss():
    signal = proposal(stop_loss_price=Decimal(48000))
    from autotrader.engine.signals import ExecutionAuthorization

    authorization = ExecutionAuthorization.issue(signal, Decimal("0.001"), "risk-v1")
    assert authorization.stop_loss_price == Decimal(48000)


def test_risk_policy_uses_signal_stop_loss_not_unrelated_account_snapshot_data():
    limits = PortfolioRiskLimits(max_position_risk_fraction=Decimal("0.00000001"))
    policy = PortfolioRiskPolicy(limits)
    decision = policy.evaluate(
        proposal(stop_loss_price=Decimal(49999)),
        snapshot(),
    )
    assert not decision.allowed
    assert "position stop-loss risk exceeds" in decision.reason



def test_risk_policy_rejects_snapshot_for_a_different_instrument():
    policy = PortfolioRiskPolicy(PortfolioRiskLimits())
    eth_proposal = SignalProposal(
        "ETH/USDT", Side.BUY, Decimal("0.001"), Decimal("0.8"),
        "candidate-1", datetime.now(timezone.utc), "mismatched instrument",
        stop_loss_price=Decimal(49000),
    )
    decision = policy.evaluate(eth_proposal, snapshot())
    assert not decision.allowed
    assert decision.approved_quantity == Decimal(0)
    assert "instrument does not match" in decision.reason


def test_risk_snapshot_requires_an_instrument_identity():
    values = {
        "instrument_id": "", "equity": Decimal(10000), "available_margin": Decimal(5000),
        "gross_exposure": Decimal(0), "current_instrument_exposure": Decimal(0),
        "current_instrument_quantity": Decimal(0), "open_positions": 0,
        "leverage": Decimal(1), "daily_start_equity": Decimal(10000),
        "peak_equity": Decimal(10000), "mark_price": Decimal(50000),
        "contract_multiplier": Decimal(1), "market_data_at": datetime.now(timezone.utc),
        "account_state_at": datetime.now(timezone.utc),
    }
    with pytest.raises(ValueError, match="instrument_id"):
        AccountRiskSnapshot(**values)



@pytest.mark.parametrize("changes, message", [
    ({"peak_equity": Decimal(9000)}, "peak_equity"),
    ({"gross_exposure": Decimal(100), "current_instrument_exposure": Decimal(101)},
     "gross portfolio exposure"),
    ({"open_positions": True}, "non-negative integer"),
    ({"trading_enabled": 1}, "must be booleans"),
])
def test_account_risk_snapshot_rejects_inconsistent_or_untyped_state(changes, message):
    error_type = TypeError if "trading_enabled" in changes else ValueError
    with pytest.raises(error_type, match=message):
        snapshot(**changes)


@pytest.mark.parametrize("field", ["max_open_positions", "max_market_data_age_seconds",
                                   "max_account_state_age_seconds"])
def test_risk_limits_reject_boolean_integer_limits(field):
    with pytest.raises(ValueError, match="positive integers"):
        PortfolioRiskLimits(**{field: True})


@pytest.mark.parametrize(
    "changes",
    [
        {
            "current_instrument_quantity": Decimal("0.1"),
            "current_instrument_exposure": Decimal(0),
            "gross_exposure": Decimal(0),
            "open_positions": 1,
        },
        {
            "current_instrument_quantity": Decimal("0.1"),
            "current_instrument_exposure": Decimal(1000),
            "gross_exposure": Decimal(1000),
            "open_positions": 1,
        },
        {
            "current_instrument_quantity": Decimal("0.1"),
            "current_instrument_exposure": Decimal(6000),
            "gross_exposure": Decimal(6000),
            "open_positions": 1,
        },
    ],
)
def test_risk_snapshot_rejects_position_exposure_inconsistent_with_quantity(changes):
    with pytest.raises(ValueError, match="quantity \\* mark price \\* contract multiplier"):
        snapshot(**changes)


def test_risk_snapshot_requires_open_position_for_nonzero_quantity():
    with pytest.raises(ValueError, match="requires an open position"):
        snapshot(
            current_instrument_quantity=Decimal("0.1"),
            current_instrument_exposure=Decimal(5000),
            gross_exposure=Decimal(5000),
        )



def test_pretrade_gate_rejects_market_metadata_for_another_symbol():
    gate = IndependentRiskGate.from_portfolio_policy(PortfolioRiskPolicy(PortfolioRiskLimits()))
    market = {
        "symbol": "ETH/USDT", "type": "spot", "spot": True, "active": True,
        "limits": {"amount": {"min": "0.0001"}, "cost": {"min": "5"}},
    }
    result = gate.authorize(proposal(), snapshot(market_metadata=market))
    assert not result.approved
    assert "does not match" in result.reason


def test_pretrade_gate_rejects_unclassified_market_type():
    gate = IndependentRiskGate.from_portfolio_policy(PortfolioRiskPolicy(PortfolioRiskLimits()))
    market = {
        "symbol": "BTC/USDT", "active": True,
        "limits": {"amount": {"min": "0.0001"}, "cost": {"min": "5"}},
    }
    result = gate.authorize(proposal(), snapshot(market_metadata=market))
    assert not result.approved
    assert "unclassified" in result.reason



def test_pretrade_gate_validates_limit_price_instead_of_only_mark_price():
    gate = IndependentRiskGate.from_portfolio_policy(PortfolioRiskPolicy(PortfolioRiskLimits()))
    market = {
        "symbol": "BTC/USDT", "type": "spot", "spot": True, "active": True,
        "limits": {
            "amount": {"min": "0.0001", "max": "1"},
            "price": {"min": "1", "max": "50000"},
            "cost": {"min": "5", "max": "1000"},
        },
    }
    signal = proposal(
        qty="0.001",
        stop_loss_price=Decimal(49000),
        order_type="limit",
        limit_price=Decimal(51000),
    )
    result = gate.authorize(signal, snapshot(market_metadata=market))
    assert not result.approved
    assert "price_above_maximum" in result.reason


def test_pretrade_gate_requires_explicit_leverage_for_linear_derivatives():
    gate = IndependentRiskGate.from_portfolio_policy(PortfolioRiskPolicy(PortfolioRiskLimits()))
    market = {
        "symbol": "BTC/USDT", "type": "swap", "swap": True,
        "linear": True, "inverse": False, "active": True, "contractSize": "0.001",
        "limits": {"amount": {"min": "1"}, "cost": {"min": "5"}},
    }
    result = gate.authorize(
        proposal(qty="1", stop_loss_price=Decimal(49000)),
        snapshot(contract_multiplier=Decimal("0.001"), market_metadata=market),
    )
    assert not result.approved
    assert "explicit leverage" in result.reason


def test_limit_buy_stop_loss_must_be_below_current_market_reference():
    policy = PortfolioRiskPolicy(PortfolioRiskLimits())
    signal = proposal(
        stop_loss_price=Decimal(105),
        order_type="limit",
        limit_price=Decimal(110),
    )
    decision = policy.evaluate(signal, snapshot(mark_price=Decimal(100)))
    assert not decision.allowed
    assert "current market reference" in decision.reason


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_event_store_rejects_non_finite_json_numbers(value, tmp_path):
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'invalid-json-number.db'}")
    store.initialize()
    event = EventEnvelope(EventType.SIGNAL_PROPOSED, "test", {"value": value})
    with pytest.raises(ValueError, match="finite JSON numbers"):
        store.append(event)
    assert store.read_after() == []
    store.close()

def test_excess_account_leverage_does_not_block_a_reduce_only_sell():
    policy = PortfolioRiskPolicy(PortfolioRiskLimits())
    state = snapshot(
        leverage=Decimal(5),
        current_instrument_quantity=Decimal("0.1"),
        current_instrument_exposure=Decimal(5000),
        gross_exposure=Decimal(5000),
        open_positions=1,
    )
    decision = policy.evaluate(proposal(Side.SELL, "0.05"), state)
    assert decision.allowed
    assert decision.approved_quantity == Decimal("0.05")


def test_excess_requested_leverage_still_blocks_a_risk_reducing_sell():
    policy = PortfolioRiskPolicy(PortfolioRiskLimits())
    state = snapshot(
        leverage=Decimal(5),
        current_instrument_quantity=Decimal("0.1"),
        current_instrument_exposure=Decimal(5000),
        gross_exposure=Decimal(5000),
        open_positions=1,
    )
    decision = policy.evaluate(
        proposal(Side.SELL, "0.05", leverage=Decimal(3)),
        state,
    )
    assert not decision.allowed
    assert "requested order leverage" in decision.reason


def test_order_lookup_is_not_limited_to_the_recent_500_orders(tmp_path):
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'order-lookup.db'}")
    store.initialize()
    now = datetime.now(timezone.utc)
    records = [
        OrderRecord(
            id=str(uuid4()),
            venue="bybit",
            venue_order_id=f"venue-{index}",
            client_order_id=f"client-{index}",
            instrument_id="BTC/USDT",
            side="buy",
            order_type="limit",
            status="closed",
            quantity=Decimal("0.001"),
            filled_quantity=Decimal("0.001"),
            updated_at=now + timedelta(seconds=index),
        )
        for index in range(501)
    ]
    with store._sessions.begin() as session:
        session.add_all(records)

    # The normal history view is intentionally paginated to the newest 500.
    assert len(store.list_orders(venue="bybit", limit=500)) == 500
    assert store.find_order(venue="bybit", venue_order_id="venue-0") is not None
    assert store.find_order(venue="bybit", client_order_id="client-0") is not None
    store.close()


def test_order_lookup_requires_exactly_one_identity(tmp_path):
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'order-lookup-validation.db'}")
    store.initialize()
    with pytest.raises(ValueError, match="exactly one"):
        store.find_order(venue="bybit")
    with pytest.raises(ValueError, match="exactly one"):
        store.find_order(venue="bybit", venue_order_id="v1", client_order_id="c1")
    store.close()



def test_order_fill_lookup_is_not_limited_by_global_recent_fill_page(tmp_path):
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'order-fill-history.db'}")
    store.initialize()
    now = datetime.now(timezone.utc)
    target_order_id = "older-order"
    with store._sessions.begin() as session:
        session.add(FillRecord(
            id="old-target-fill",
            venue="bybit",
            venue_fill_id="old-target-fill",
            order_id=target_order_id,
            instrument_id="BTC/USDT",
            quantity=Decimal("0.1"),
            price=Decimal(100),
            fee=Decimal(0),
            occurred_at=now - timedelta(days=2),
        ))
        session.add_all([
            FillRecord(
                id=f"recent-fill-{index}",
                venue="bybit",
                venue_fill_id=f"recent-fill-{index}",
                order_id=f"other-order-{index}",
                instrument_id="BTC/USDT",
                quantity=Decimal("0.001"),
                price=Decimal(100),
                fee=Decimal(0),
                occurred_at=now - timedelta(seconds=index),
            )
            for index in range(10_001)
        ])
    # The legacy global 10,000-row page cannot contain the older target fill.
    assert all(fill.order_id != target_order_id for fill in store.list_fills(venue="bybit", limit=10_000))
    target_fills = store.list_fills_for_order(venue="bybit", order_id=target_order_id)
    assert len(target_fills) == 1
    assert target_fills[0].venue_fill_id == "old-target-fill"
    store.close()
