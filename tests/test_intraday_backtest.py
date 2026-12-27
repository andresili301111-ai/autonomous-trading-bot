from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from autotrader.contracts import Bar
from autotrader.intraday import (
    IntradayParameters,
    IntradayRiskPolicy,
    MarketType,
    PositionSide,
    SignalProposal,
    StrategyId,
)
from autotrader.intraday_backtest import (
    IntradayBacktestConfig,
    IntradayBacktestEngine,
)


def make_bars(
    symbol: str,
    *,
    start: datetime,
    count: int,
    minutes: int,
    overrides: dict[int, tuple[str, str, str, str]] | None = None,
) -> list[Bar]:
    result: list[Bar] = []
    previous = Decimal(100)
    for index in range(count):
        opening = previous
        close = Decimal(100)
        high = max(opening, close, Decimal(101))
        low = min(opening, close, Decimal(99))
        if overrides and index in overrides:
            opening_raw, high_raw, low_raw, close_raw = overrides[index]
            opening = Decimal(opening_raw)
            high = Decimal(high_raw)
            low = Decimal(low_raw)
            close = Decimal(close_raw)
        result.append(
            Bar(
                symbol=symbol,
                timestamp=start + timedelta(minutes=minutes * index),
                open=opening,
                high=high,
                low=low,
                close=close,
                volume=Decimal(100000),
            )
        )
        previous = close
    return result


class OneSignalSuite:
    parameters = IntradayParameters()

    def __init__(self, *, signal_at: int = 59, max_holding_bars: int = 12) -> None:
        self.signal_at = signal_at
        self.max_holding_bars = max_holding_bars
        self.sent = False

    def select_one(self, bars_15m, bars_1h, market_type):
        if len(bars_15m) == self.signal_at + 1 and not self.sent:
            self.sent = True
            return SignalProposal(
                strategy_id=StrategyId.DONCHIAN_BREAKOUT,
                symbol="BTCUSDT",
                side=PositionSide.LONG,
                signal_time=bars_15m[-1].timestamp,
                reference_price=bars_15m[-1].close,
                atr=Decimal(1),
                stop_atr_multiple=Decimal("1.5"),
                reward_risk=Decimal(2),
                max_holding_bars=self.max_holding_bars,
                score=88,
                rationale="test signal",
            )
        return None


def config() -> IntradayBacktestConfig:
    return IntradayBacktestConfig(
        initial_equity=Decimal(10000),
        fee_rate=Decimal("0.001"),
        slippage_rate=Decimal("0.0005"),
        lot_step=Decimal("0.001"),
        tick_size=Decimal("0.1"),
        max_order_notional=Decimal(25),
        min_quantity=Decimal("0.001"),
        min_notional=Decimal(5),
        risk_policy=IntradayRiskPolicy(
            risk_fraction=Decimal("0.0025"),
            max_daily_loss_fraction=Decimal("0.01"),
            max_drawdown_fraction=Decimal("0.05"),
            max_margin_allocation_fraction=Decimal("0.25"),
            max_leverage=Decimal(1),
            max_trades_per_day=4,
            max_open_positions=2,
            max_holding_bars=12,
        ),
    )


def datasets(
    *,
    overrides: dict[int, tuple[str, str, str, str]] | None = None,
    count: int = 64,
) -> tuple[list[Bar], list[Bar]]:
    start_15m = datetime(2026, 1, 2, tzinfo=timezone.utc)
    start_1h = start_15m - timedelta(hours=60)
    bars_15m = make_bars(
        "BTCUSDT", start=start_15m, count=count, minutes=15, overrides=overrides
    )
    bars_1h = make_bars("BTCUSDT", start=start_1h, count=60, minutes=60)
    return bars_15m, bars_1h


def test_entry_fills_at_next_bar_open_and_take_profit_is_executed() -> None:
    bars_15m, bars_1h = datasets(
        overrides={60: ("100", "104", "99", "103")}
    )
    result = IntradayBacktestEngine(config(), OneSignalSuite()).run(bars_15m, bars_1h)

    assert len(result.trades) == 1
    trade = result.trades[0]
    assert trade.entry_timestamp == bars_15m[60].timestamp
    assert trade.entry_price == Decimal("100.1")
    assert trade.quantity * trade.entry_price <= Decimal(25)
    assert trade.quantity * trade.entry_price >= Decimal(5)
    assert trade.exit_reason == "take_profit"
    assert trade.exit_price > trade.entry_price
    assert trade.net_pnl > Decimal(0)
    assert result.metrics.closed_trades == 1


def test_stop_loss_wins_when_both_bracket_legs_are_touched_in_one_bar() -> None:
    bars_15m, bars_1h = datasets(
        overrides={60: ("100", "104", "98", "100")}
    )
    result = IntradayBacktestEngine(config(), OneSignalSuite()).run(bars_15m, bars_1h)

    assert len(result.trades) == 1
    assert result.trades[0].exit_reason == "stop_loss"
    assert result.trades[0].net_pnl < Decimal(0)


def test_time_stop_exits_at_the_next_bar_open() -> None:
    bars_15m, bars_1h = datasets(
        overrides={
            60: ("100", "101", "99", "100.5"),
            61: ("100.5", "101.5", "99.5", "101"),
            62: ("102", "102.5", "101.5", "102"),
        }
    )
    result = IntradayBacktestEngine(
        config(), OneSignalSuite(max_holding_bars=2)
    ).run(bars_15m, bars_1h)

    assert len(result.trades) == 1
    assert result.trades[0].exit_reason == "time_stop"
    assert result.trades[0].exit_timestamp == bars_15m[62].timestamp


def test_futures_backtest_is_rejected_until_margin_and_funding_are_modeled() -> None:
    bars_15m, bars_1h = datasets()
    with pytest.raises(NotImplementedError, match="Futures backtesting requires"):
        IntradayBacktestEngine(config(), OneSignalSuite()).run(
            bars_15m, bars_1h, MarketType.FUTURES
        )


def test_only_completed_higher_timeframe_bars_are_passed_to_strategy() -> None:
    start_15m = datetime(2026, 1, 2, tzinfo=timezone.utc)
    start_1h = start_15m - timedelta(hours=60)
    bars_15m = make_bars("BTCUSDT", start=start_15m, count=64, minutes=15)
    bars_1h = make_bars("BTCUSDT", start=start_1h, count=80, minutes=60)

    class LookaheadGuard:
        parameters = IntradayParameters()
        saw_future_bar = False

        def select_one(self, candles_15m, candles_1h, market_type):
            if any(item.timestamp > candles_15m[-1].timestamp for item in candles_1h):
                self.saw_future_bar = True

    suite = LookaheadGuard()
    IntradayBacktestEngine(config(), suite).run(bars_15m, bars_1h)

    assert suite.saw_future_bar is False



def test_venue_minimum_notional_blocks_too_small_entry() -> None:
    bars_15m, bars_1h = datasets(
        overrides={60: ("100", "104", "99", "103")}
    )
    restrictive = replace(config(), min_notional=Decimal(5000))
    result = IntradayBacktestEngine(restrictive, OneSignalSuite()).run(bars_15m, bars_1h)

    assert result.trades == ()
    assert result.unfilled_entry_signals == 1



def test_strategy_receives_bounded_rolling_windows() -> None:
    start_15m = datetime(2026, 1, 2, tzinfo=timezone.utc)
    start_1h = start_15m - timedelta(hours=300)
    bars_15m = make_bars("BTCUSDT", start=start_15m, count=300, minutes=15)
    bars_1h = make_bars("BTCUSDT", start=start_1h, count=300, minutes=60)

    class WindowGuard:
        parameters = IntradayParameters()
        max_15m = 0
        max_1h = 0

        def select_one(self, candles_15m, candles_1h, market_type):
            self.max_15m = max(self.max_15m, len(candles_15m))
            self.max_1h = max(self.max_1h, len(candles_1h))
            return None

    suite = WindowGuard()
    IntradayBacktestEngine(config(), suite).run(bars_15m, bars_1h)

    assert suite.max_15m == 250
    assert suite.max_1h == 250
