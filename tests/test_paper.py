from datetime import datetime, timedelta, timezone
from decimal import Decimal

from autotrader.contracts import Bar
from autotrader.paper import initial_paper_state, process_paper_bar, validate_paper_config, warmup_paper_state


CONFIG = {
    "symbol": "BTCUSDT",
    "interval": "1m",
    "strategy": "sma_cross",
    "fast_period": 1,
    "slow_period": 2,
    "quantity": "1",
    "initial_cash": "10000",
    "fee_rate": "0.001",
    "slippage_rate": "0.0005",
    "max_order_notional": "1000",
    "max_position_notional": "2000",
    "max_daily_loss_fraction": "0.05",
    "max_drawdown_fraction": "0.10",
    "max_open_positions": 1,
}


def bar(minute, open_price, close_price):
    timestamp = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=minute)
    high = max(open_price, close_price) + 1
    low = min(open_price, close_price) - 1
    return Bar(
        symbol="BTCUSDT",
        timestamp=timestamp,
        open=Decimal(str(open_price)),
        high=Decimal(str(high)),
        low=Decimal(str(low)),
        close=Decimal(str(close_price)),
        volume=Decimal("100"),
    )


def test_paper_config_requires_explicit_risk_limits():
    incomplete = dict(CONFIG)
    del incomplete["max_daily_loss_fraction"]
    try:
        validate_paper_config(incomplete)
    except ValueError as error:
        assert "max_daily_loss_fraction" in str(error)
    else:
        raise AssertionError("risk configuration must be explicit")


def test_paper_signal_fills_on_next_bar_and_stays_simulated():
    config = validate_paper_config(CONFIG)
    state = initial_paper_state(config)

    for candle in (bar(0, 100, 100), bar(1, 100, 99), bar(2, 99, 102)):
        state, _ = process_paper_bar(state, candle, config)

    assert state["pending_order"]["side"] == "buy"

    state, events = process_paper_bar(state, bar(3, 102, 103), config)

    assert events[0]["type"] == "fill"
    assert events[0]["side"] == "buy"
    assert Decimal(state["position_quantity"]) == Decimal("1")
    assert Decimal(state["cash"]) < Decimal("10000")
    assert state["trading_enabled"] is False


def test_paper_duplicate_candle_is_idempotent():
    config = validate_paper_config(CONFIG)
    state = initial_paper_state(config)
    candle = bar(0, 100, 100)
    state, _ = process_paper_bar(state, candle, config)

    unchanged, events = process_paper_bar(state, candle, config)

    assert unchanged == state
    assert events == []


def test_warmup_seeds_indicators_without_creating_historical_trades():
    config = validate_paper_config(CONFIG)
    history = [bar(0, 100, 100), bar(1, 100, 99)]
    state = warmup_paper_state(config, history)

    assert state["last_bar_timestamp"] == history[-1].timestamp.isoformat()
    assert state["pending_order"] is None
    assert state["position_quantity"] == "0"
    assert state["previous_fast"] is not None
    assert state["previous_slow"] is not None


def test_paper_session_requires_explicit_strategy():
    config = dict(CONFIG)
    del config["strategy"]
    try:
        validate_paper_config(config)
    except ValueError as error:
        assert "strategy" in str(error)
    else:
        raise AssertionError("strategy selection must be explicit")
