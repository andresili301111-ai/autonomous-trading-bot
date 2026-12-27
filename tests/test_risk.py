from decimal import Decimal

import pytest

from autotrader.contracts import OrderIntent, Side
from autotrader.risk import (
    RiskLimits,
    RiskManager,
    RiskSnapshot,
    TradingState,
    size_position_by_stop,
)


D = Decimal


def limits():
    return RiskLimits(
        max_order_notional=D("2000"),
        max_position_notional=D("5000"),
        max_daily_loss_fraction=D("0.05"),
        max_drawdown_fraction=D("0.10"),
        max_open_positions=3,
    )


def snapshot(**overrides):
    values = {
        "equity": D("10000"),
        "day_start_equity": D("10000"),
        "peak_equity": D("10000"),
        "current_position_quantity": D("0"),
        "mark_price": D("100"),
        "open_positions_count": 0,
        "contract_multiplier": D("1"),
    }
    values.update(overrides)
    return RiskSnapshot(**values)


def intent(side=Side.BUY, quantity="2"):
    return OrderIntent("TEST", side, D(quantity), "unit test")


def test_risk_manager_approves_order_inside_all_limits():
    decision = RiskManager(limits()).evaluate(intent(), snapshot())
    assert decision.allowed
    assert decision.state is TradingState.ACTIVE


def test_risk_manager_rejects_order_notional_breach():
    decision = RiskManager(limits()).evaluate(intent(quantity="21"), snapshot())
    assert not decision.allowed
    assert "order notional" in decision.reason


def test_risk_manager_rejects_resulting_position_notional_breach():
    decision = RiskManager(limits()).evaluate(
        intent(quantity="20"),
        snapshot(current_position_quantity=D("31"), open_positions_count=1),
    )
    assert not decision.allowed
    assert "position notional" in decision.reason


def test_risk_manager_rejects_new_position_when_position_count_is_full():
    decision = RiskManager(limits()).evaluate(
        intent(quantity="1"), snapshot(open_positions_count=3)
    )
    assert not decision.allowed
    assert "open positions" in decision.reason


def test_daily_loss_enters_reducing_state_and_blocks_new_entries():
    manager = RiskManager(limits())
    state = snapshot(equity=D("9500"))
    buy = manager.evaluate(intent(), state)
    sell = manager.evaluate(
        intent(Side.SELL, "1"),
        snapshot(equity=D("9500"), current_position_quantity=D("2")),
    )
    assert not buy.allowed
    assert buy.state is TradingState.REDUCING
    assert sell.allowed
    assert sell.state is TradingState.REDUCING


def test_drawdown_blocks_new_entries():
    decision = RiskManager(limits()).evaluate(
        intent(), snapshot(equity=D("8900"), day_start_equity=D("10000"))
    )
    assert not decision.allowed
    assert decision.state is TradingState.REDUCING


def test_sell_cannot_create_short_position():
    decision = RiskManager(limits()).evaluate(
        intent(Side.SELL, "1"), snapshot(current_position_quantity=D("0"))
    )
    assert not decision.allowed
    assert "short" in decision.reason


def test_non_positive_equity_halts_all_intents():
    decision = RiskManager(limits()).evaluate(
        intent(Side.SELL, "1"),
        snapshot(equity=D("0"), current_position_quantity=D("2")),
    )
    assert not decision.allowed
    assert decision.state is TradingState.HALTED


def test_position_sizing_rounds_down_to_lot_step():
    quantity = size_position_by_stop(
        equity=D("10000"),
        risk_fraction=D("0.01"),
        entry_price=D("100"),
        stop_price=D("95"),
        contract_multiplier=D("1"),
        estimated_round_trip_cost_per_unit=D("0.5"),
        lot_step=D("0.1"),
    )
    assert quantity == D("18.1")


def test_position_sizing_rejects_stop_not_below_long_entry():
    with pytest.raises(ValueError, match="below entry"):
        size_position_by_stop(
            equity=D("10000"),
            risk_fraction=D("0.01"),
            entry_price=D("100"),
            stop_price=D("100"),
            contract_multiplier=D("1"),
            estimated_round_trip_cost_per_unit=D("0"),
            lot_step=D("1"),
        )



def test_risk_limits_reject_boolean_position_count():
    with pytest.raises(ValueError, match="positive integer"):
        RiskLimits(
            max_order_notional=D("2000"),
            max_position_notional=D("5000"),
            max_daily_loss_fraction=D("0.05"),
            max_drawdown_fraction=D("0.10"),
            max_open_positions=True,
        )


@pytest.mark.parametrize(
    "changes",
    [
        {"equity": 10000.0},
        {"current_position_quantity": 1.0},
        {"open_positions_count": True},
        {"mark_price": 100.0},
    ],
)
def test_risk_snapshot_rejects_untyped_numeric_fields(changes):
    with pytest.raises(ValueError):
        snapshot(**changes)


def test_risk_manager_fails_closed_for_invalid_runtime_inputs():
    decision = RiskManager(limits()).evaluate(intent(), {"equity": D("10000")})
    assert not decision.allowed
    assert decision.state is TradingState.HALTED


def test_position_sizing_rejects_non_decimal_values():
    with pytest.raises(ValueError, match="entry_price"):
        size_position_by_stop(
            equity=D("10000"),
            risk_fraction=D("0.01"),
            entry_price=100.0,
            stop_price=D("95"),
            contract_multiplier=D("1"),
            estimated_round_trip_cost_per_unit=D("0.5"),
            lot_step=D("0.1"),
        )
