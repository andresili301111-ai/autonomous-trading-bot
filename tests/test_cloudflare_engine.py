from __future__ import annotations

import time

import pytest
from decimal import Decimal

from engine_core import evaluate


def payload(*, closes=None, now_ms=None, account_overrides=None):
    if now_ms is None:
        now_ms = time.time_ns() // 1_000_000
    if closes is None:
        closes = [100] * 21
    bars = [
        {"timestamp_ms": now_ms - (len(closes) - index) * 60_000, "close": str(close)}
        for index, close in enumerate(closes)
    ]
    account = {
        "updated_at_ms": now_ms,
        "mark_price": "100",
        "equity": "1000",
        "available_balance": "1000",
        "position_qty": "0",
        "daily_start_equity": "1000",
        "peak_equity": "1000",
        "gross_exposure": "0",
        "open_positions": 0,
    }
    account.update(account_overrides or {})
    return {
        "account_mode": "demo",
        "market_type": "spot",
        "symbol": "BTCUSDT",
        "market_data_timestamp_ms": now_ms,
        "market": {
            "active": True,
            "qty_step": "0.00001",
            "min_qty": "0.00001",
            "min_notional": "5",
            "tick_size": "0.1",
        },
        "bars": bars,
        "account": account,
        "config": {"order_notional_usdt": "10"},
    }


def run(data):
    return evaluate(data, now_ms=data["market_data_timestamp_ms"])


def bullish_payload():
    # Previous fast and slow averages are equal; the last close crosses upward.
    return payload(closes=[100] * 20 + [110])


def test_no_crossover_does_not_create_a_proposal():
    result = run(payload())
    assert result["signal"] is None
    assert result["allowed"] is False
    assert result["reason"] == "no moving-average crossover"


def test_explicit_demo_test_order_bypasses_only_the_sma_entry_condition():
    data = payload()
    data["config"]["manual_test_order"] = True
    result = run(data)
    assert result["signal"] == "buy"
    assert result["allowed"] is True
    assert result["reason"] == "explicitly confirmed Demo test order; Spot risk limits passed"
    assert Decimal(result["quote_notional"]) <= Decimal("10")
    assert Decimal(result["stop_loss_price"]) < Decimal("100")
    assert Decimal(result["take_profit_price"]) > Decimal("100")


def test_demo_test_order_still_obeys_existing_position_risk_gate():
    data = payload(account_overrides={"position_qty": "0.01", "open_positions": 1,
                                      "gross_exposure": "1"})
    data["config"]["manual_test_order"] = True
    result = run(data)
    assert result["allowed"] is False
    assert "existing Spot position" in result["reason"]


def test_bullish_cross_is_capped_and_includes_protective_stop():
    result = run(bullish_payload())
    assert result["signal"] == "buy"
    assert result["allowed"] is True
    assert Decimal(result["quantity"]) == Decimal("0.1")
    assert Decimal(result["quote_notional"]) == Decimal(10)
    assert result["stop_loss_price"] == "98.0"
    assert result["take_profit_price"] == "104.0"
    assert result["risk_policy"] == "spot-demo-v1"


def test_live_mode_is_rejected():
    data = bullish_payload()
    data["account_mode"] = "live"
    result = run(data)
    assert result["allowed"] is False
    assert "Demo" in result["reason"]


def test_stale_market_data_fails_closed():
    data = bullish_payload()
    data["market_data_timestamp_ms"] -= 30_000
    result = evaluate(data)
    assert result["allowed"] is False
    assert "stale" in result["reason"]


def test_stale_account_data_fails_closed():
    data = bullish_payload()
    data["account"]["updated_at_ms"] -= 10_000
    result = evaluate(data)
    assert result["allowed"] is False
    assert "account snapshot is stale" in result["reason"]


def test_daily_loss_limit_fails_closed():
    data = bullish_payload()
    data["account"]["equity"] = "960"
    result = evaluate(data)
    assert result["allowed"] is False
    assert "daily loss" in result["reason"]


def test_entry_is_blocked_when_spot_inventory_exists():
    data = bullish_payload()
    data["account"]["position_qty"] = "0.01"
    data["account"]["open_positions"] = 1
    data["account"]["gross_exposure"] = "1"
    result = evaluate(data)
    assert result["allowed"] is False
    assert "existing Spot position" in result["reason"]


def test_bearish_cross_keeps_exit_on_exchange_managed_oco():
    data = payload(
        closes=[110] * 20 + [90],
        account_overrides={
            "position_qty": "0.05",
            "open_positions": 1,
            "gross_exposure": "5",
        },
    )
    result = evaluate(data)
    assert result["signal"] is None
    assert result["allowed"] is False
    assert "OCO bracket controls exits" in result["reason"]


def test_bearish_cross_never_opens_a_short_position():
    data = payload(closes=[110] * 20 + [90])
    result = evaluate(data)
    assert result["allowed"] is False
    assert "OCO bracket controls exits" in result["reason"]


def test_inactive_market_fails_closed():
    data = bullish_payload()
    data["market"]["active"] = None
    result = evaluate(data)
    assert result["allowed"] is False
    assert "inactive" in result["reason"]


def test_derivatives_are_not_enabled_in_initial_cloudflare_release():
    data = bullish_payload()
    data["market_type"] = "linear"
    result = evaluate(data)
    assert result["allowed"] is False
    assert "Spot only" in result["reason"]



def test_negative_open_position_count_fails_closed():
    data = bullish_payload()
    data["account"]["open_positions"] = -1
    data["account"]["gross_exposure"] = "10"
    result = run(data)
    assert result["allowed"] is False
    assert "negative" in result["reason"]


@pytest.mark.parametrize("field", ["position_qty", "gross_exposure", "open_positions"])
def test_missing_position_risk_fields_fail_closed(field):
    data = bullish_payload()
    del data["account"][field]
    with pytest.raises((ValueError, TypeError)):
        run(data)
