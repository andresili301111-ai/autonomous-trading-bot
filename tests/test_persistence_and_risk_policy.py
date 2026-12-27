from datetime import datetime, timezone
from decimal import Decimal

import pytest

from autotrader.contracts import Side
from autotrader.engine.events import EventEnvelope, EventType
from autotrader.engine.signals import SignalProposal
from autotrader.persistence.store import SqlAlchemyEventStore
from autotrader.risk_policy import AccountRiskSnapshot, PortfolioRiskLimits, PortfolioRiskPolicy


def proposal(side=Side.BUY, qty="0.001"):
    return SignalProposal("BTC/USDT", side, Decimal(qty), Decimal("0.8"), "candidate-1",
                          datetime.now(timezone.utc), "test proposal")


def snapshot(**changes):
    values = {"equity": Decimal(10000), "available_margin": Decimal(5000),
              "gross_exposure": Decimal(0), "current_instrument_exposure": Decimal(0),
              "current_instrument_quantity": Decimal(0), "open_positions": 0,
              "leverage": Decimal(1), "daily_start_equity": Decimal(10000),
              "peak_equity": Decimal(10000), "mark_price": Decimal(50000),
              "contract_multiplier": Decimal(1), "market_data_at": datetime.now(timezone.utc),
              "stop_loss_price": Decimal(49000)}
    values.update(changes)
    return AccountRiskSnapshot(**values)


def test_event_store_is_durable_and_idempotent(tmp_path):
    store = SqlAlchemyEventStore(f"sqlite:///{tmp_path / 'events.db'}")
    store.initialize()
    event = EventEnvelope(EventType.SIGNAL_PROPOSED, "test", {"x": 1})
    assert store.append(event) is True
    assert store.append(event) is False
    assert len(store.read_after()) == 1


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
        current_instrument_exposure=Decimal(5000))).allowed


def test_policy_requires_stop_and_enforces_position_risk():
    policy = PortfolioRiskPolicy(PortfolioRiskLimits())
    assert not policy.evaluate(proposal(), snapshot(stop_loss_price=None)).allowed
    assert not policy.evaluate(proposal(qty="0.02"), snapshot()).allowed


def test_risk_gate_uses_concrete_portfolio_policy():
    from autotrader.engine.risk_gate import IndependentRiskGate
    gate = IndependentRiskGate.from_portfolio_policy(PortfolioRiskPolicy(PortfolioRiskLimits()))
    assert gate.authorize(proposal(), snapshot()).approved
    assert not gate.authorize(proposal(), snapshot(account_mode="live")).approved


def test_signal_rejects_untyped_side():
    with pytest.raises(ValueError, match="side"):
        SignalProposal("BTC/USDT", "sell", Decimal("0.1"), Decimal("0.5"),
                       "m1", datetime.now(timezone.utc), "bad side")
