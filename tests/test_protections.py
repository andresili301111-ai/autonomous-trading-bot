from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from autotrader.protections import ClosedTradeRecord, ProtectionConfig, ProtectionManager

NOW = datetime(2026, 12, 27, 12, tzinfo=timezone.utc)
D = Decimal


def trade(pair="BTC/USDT", hours=1, profit="-0.01", reason="stop_loss"):
    return ClosedTradeRecord(pair, NOW - timedelta(hours=hours), D(profit), reason)


def test_stoploss_guard_blocks_only_new_entries_for_pair():
    manager = ProtectionManager(ProtectionConfig(stoploss_trade_limit=2, stoploss_cooldown=timedelta(hours=3)))
    history = [trade(hours=1), trade(hours=2)]
    blocked = manager.evaluate_entry("BTC/USDT", now=NOW, closed_trades=history)
    allowed = manager.evaluate_entry("ETH/USDT", now=NOW, closed_trades=history)
    assert not blocked.allowed
    assert blocked.locked_until == NOW + timedelta(hours=1)
    expired = manager.evaluate_entry(
        "BTC/USDT", now=NOW + timedelta(hours=1), closed_trades=history
    )
    assert expired.allowed
    assert "stoploss guard" in blocked.reasons[0]
    assert allowed.allowed


def test_global_stoploss_guard_blocks_other_pairs_when_enabled():
    manager = ProtectionManager(ProtectionConfig(stoploss_trade_limit=2, stoploss_cooldown=timedelta(minutes=30), stoploss_global=True))
    decision = manager.evaluate_entry("ETH/USDT", now=NOW, closed_trades=[trade(hours=1), trade(hours=2)])
    assert not decision.allowed


def test_cooldown_uses_latest_pair_close_and_expires_at_exact_boundary():
    manager = ProtectionManager(ProtectionConfig(cooldown_period=timedelta(hours=2)))
    history = [trade(hours=4, reason="take_profit"), trade(hours=1)]
    blocked = manager.evaluate_entry("BTC/USDT", now=NOW, closed_trades=history)
    expired = manager.evaluate_entry("BTC/USDT", now=NOW + timedelta(hours=1), closed_trades=history)
    assert not blocked.allowed
    assert blocked.locked_until == NOW + timedelta(hours=1)
    assert expired.allowed


def test_low_profit_pair_lock_uses_average_of_recent_closed_trade_returns():
    manager = ProtectionManager(ProtectionConfig(low_profit_min_trades=3, low_profit_min_average=D("0"), low_profit_cooldown=timedelta(days=1)))
    decision = manager.evaluate_entry("BTC/USDT", now=NOW, closed_trades=[
        trade(hours=1, profit="-0.02", reason="signal_exit"),
        trade(hours=2, profit="-0.01", reason="signal_exit"),
        trade(hours=3, profit="0.01", reason="signal_exit"),
    ])
    assert not decision.allowed
    assert "low-profit pair" in decision.reasons[0]


def test_future_and_out_of_window_trades_do_not_trigger_protections():
    manager = ProtectionManager(ProtectionConfig(stoploss_trade_limit=2, stoploss_lookback=timedelta(hours=2), stoploss_cooldown=timedelta(hours=1)))
    future = ClosedTradeRecord("BTC/USDT", NOW + timedelta(minutes=1), D("-0.1"), "stop_loss")
    decision = manager.evaluate_entry("BTC/USDT", now=NOW, closed_trades=[trade(hours=3), future])
    assert decision.allowed


def test_multiple_rules_keep_the_longest_lock_expiry():
    manager = ProtectionManager(ProtectionConfig(cooldown_period=timedelta(hours=2), stoploss_trade_limit=2, stoploss_cooldown=timedelta(hours=4)))
    decision = manager.evaluate_entry("BTC/USDT", now=NOW, closed_trades=[trade(hours=1), trade(hours=2)])
    assert not decision.allowed
    assert decision.locked_until == NOW + timedelta(hours=4)
    assert len(decision.reasons) == 2


@pytest.mark.parametrize("bad_now", ["2026-12-27T12:00:00Z", datetime(2026, 12, 27)])
def test_protection_requires_timezone_aware_now(bad_now):
    with pytest.raises(ValueError, match="timezone-aware"):
        ProtectionManager().evaluate_entry("BTC/USDT", now=bad_now, closed_trades=[])


def test_protection_rejects_invalid_trade_and_boolean_limits():
    with pytest.raises(ValueError, match="finite Decimal"):
        ClosedTradeRecord("BTC/USDT", NOW, D("NaN"), "stop_loss")
    with pytest.raises(ValueError, match="positive integer"):
        ProtectionConfig(stoploss_trade_limit=True)


def test_protection_manager_rejects_untyped_config():
    with pytest.raises(TypeError, match="ProtectionConfig"):
        ProtectionManager({})
