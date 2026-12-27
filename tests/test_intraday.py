from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from autotrader.contracts import Bar
from autotrader.intraday import (
    IntradayParameters,
    IntradayRiskPolicy,
    IntradayStrategySuite,
    MarketType,
    PositionSide,
    SignalProposal,
    StrategyId,
    _adx,
    build_trade_plan,
)


def make_bars(
    symbol: str,
    closes: list[Decimal],
    *,
    minutes: int,
    volumes: list[Decimal] | None = None,
) -> list[Bar]:
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    result: list[Bar] = []
    previous = closes[0]
    for index, close in enumerate(closes):
        opening = previous
        wick = Decimal("0.15")
        high = max(opening, close) + wick
        low = min(opening, close) - wick
        result.append(
            Bar(
                symbol=symbol,
                timestamp=start + timedelta(minutes=minutes * index),
                open=opening,
                high=high,
                low=low,
                close=close,
                volume=volumes[index] if volumes else Decimal(1000),
            )
        )
        previous = close
    return result


def policy() -> IntradayRiskPolicy:
    return IntradayRiskPolicy(
        risk_fraction=Decimal("0.0025"),
        max_daily_loss_fraction=Decimal("0.01"),
        max_drawdown_fraction=Decimal("0.05"),
        max_margin_allocation_fraction=Decimal("0.25"),
        max_leverage=Decimal(2),
        max_trades_per_day=4,
        max_open_positions=2,
        max_holding_bars=12,
    )


def spot_policy() -> IntradayRiskPolicy:
    return IntradayRiskPolicy(
        risk_fraction=Decimal("0.0025"),
        max_daily_loss_fraction=Decimal("0.01"),
        max_drawdown_fraction=Decimal("0.05"),
        max_margin_allocation_fraction=Decimal("0.25"),
        max_leverage=Decimal(1),
        max_trades_per_day=4,
        max_open_positions=2,
        max_holding_bars=12,
    )


def signal(side: PositionSide = PositionSide.LONG) -> SignalProposal:
    return SignalProposal(
        strategy_id=StrategyId.DONCHIAN_BREAKOUT,
        symbol="BTCUSDT",
        side=side,
        signal_time=datetime(2026, 1, 1, tzinfo=timezone.utc),
        reference_price=Decimal(100),
        atr=Decimal(1),
        stop_atr_multiple=Decimal("1.5"),
        reward_risk=Decimal(2),
        max_holding_bars=12,
        score=88,
        rationale="test",
    )


def test_breakout_signal_is_confirmed_by_higher_timeframe_and_volume() -> None:
    base = [Decimal(100) + Decimal(index % 4) / Decimal(100) for index in range(79)]
    closes = base + [Decimal(110)]
    volumes = [Decimal(1000)] * 79 + [Decimal(1600)]
    bars_15m = make_bars("BTCUSDT", closes, minutes=15, volumes=volumes)
    bars_1h = make_bars(
        "BTCUSDT",
        [Decimal(100) + Decimal(index) / Decimal(10) for index in range(60)],
        minutes=60,
    )

    proposals = IntradayStrategySuite().evaluate(bars_15m, bars_1h, MarketType.FUTURES)

    breakout = [item for item in proposals if item.strategy_id is StrategyId.DONCHIAN_BREAKOUT]
    assert len(breakout) == 1
    assert breakout[0].side is PositionSide.LONG
    assert breakout[0].signal_time == bars_15m[-1].timestamp
    assert breakout[0].max_holding_bars <= 12


def test_spot_filters_short_signals_but_futures_can_emit_them() -> None:
    base = [Decimal(100) - Decimal(index % 4) / Decimal(100) for index in range(79)]
    closes = base + [Decimal(90)]
    volumes = [Decimal(1000)] * 79 + [Decimal(1600)]
    bars_15m = make_bars("BTCUSDT", closes, minutes=15, volumes=volumes)
    bars_1h = make_bars(
        "BTCUSDT",
        [Decimal(110) - Decimal(index) / Decimal(10) for index in range(60)],
        minutes=60,
    )
    suite = IntradayStrategySuite()

    futures = suite.evaluate(bars_15m, bars_1h, MarketType.FUTURES)
    spot = suite.evaluate(bars_15m, bars_1h, MarketType.SPOT)

    assert any(item.side is PositionSide.SHORT for item in futures)
    assert all(item.side is PositionSide.LONG for item in spot)


def test_strategy_rejects_mixed_symbols_and_non_chronological_bars() -> None:
    closes = [Decimal(100) + Decimal(index) / Decimal(10) for index in range(60)]
    bars_15m = make_bars("BTCUSDT", closes, minutes=15)
    bars_1h = make_bars("BTCUSDT", closes, minutes=60)
    mixed = list(bars_15m)
    mixed[-1] = Bar(
        symbol="ETHUSDT",
        timestamp=mixed[-1].timestamp,
        open=mixed[-1].open,
        high=mixed[-1].high,
        low=mixed[-1].low,
        close=mixed[-1].close,
        volume=mixed[-1].volume,
    )
    with pytest.raises(ValueError, match="multiple symbols"):
        IntradayStrategySuite().evaluate(mixed, bars_1h, MarketType.SPOT)

    unordered = list(bars_15m)
    unordered[-1] = unordered[-2]
    with pytest.raises(ValueError, match="strictly increasing"):
        IntradayStrategySuite().evaluate(unordered, bars_1h, MarketType.SPOT)


def test_trade_plan_calculates_stop_target_and_risk_sized_quantity() -> None:
    plan = build_trade_plan(
        signal(),
        entry_price=Decimal(100),
        equity=Decimal(10000),
        market_type=MarketType.SPOT,
        policy=IntradayRiskPolicy(
            risk_fraction=Decimal("0.0025"),
            max_daily_loss_fraction=Decimal("0.01"),
            max_drawdown_fraction=Decimal("0.05"),
            max_margin_allocation_fraction=Decimal("0.25"),
            max_leverage=Decimal(1),
            max_trades_per_day=4,
            max_open_positions=2,
            max_holding_bars=10,
        ),
        fee_rate=Decimal("0.001"),
        slippage_rate=Decimal("0.0005"),
        lot_step=Decimal("0.001"),
        tick_size=Decimal("0.1"),
    )

    assert plan.side is PositionSide.LONG
    assert plan.stop_loss == Decimal("98.5")
    assert plan.take_profit == Decimal("103.0")
    assert plan.quantity > Decimal(0)
    assert plan.estimated_risk <= plan.risk_budget
    assert plan.notional <= Decimal(2500)
    assert plan.max_holding_bars == 10


def test_short_futures_plan_reverses_stop_and_target() -> None:
    plan = build_trade_plan(
        signal(PositionSide.SHORT),
        entry_price=Decimal(100),
        equity=Decimal(10000),
        market_type=MarketType.FUTURES,
        policy=policy(),
        fee_rate=Decimal("0.001"),
        slippage_rate=Decimal("0.0005"),
        lot_step=Decimal("0.001"),
        tick_size=Decimal("0.1"),
    )
    assert plan.stop_loss == Decimal("101.5")
    assert plan.take_profit == Decimal("97.0")
    assert plan.side is PositionSide.SHORT


def test_spot_short_and_risk_limit_breaches_are_rejected() -> None:
    spot_policy = IntradayRiskPolicy(
        risk_fraction=Decimal("0.0025"),
        max_daily_loss_fraction=Decimal("0.01"),
        max_drawdown_fraction=Decimal("0.05"),
        max_margin_allocation_fraction=Decimal("0.25"),
        max_leverage=Decimal(1),
        max_trades_per_day=4,
        max_open_positions=2,
        max_holding_bars=12,
    )
    common = {
        "entry_price": Decimal(100),
        "equity": Decimal(10000),
        "market_type": MarketType.SPOT,
        "policy": spot_policy,
        "fee_rate": Decimal("0.001"),
        "slippage_rate": Decimal("0.0005"),
        "lot_step": Decimal("0.001"),
        "tick_size": Decimal("0.1"),
    }
    with pytest.raises(ValueError, match="cannot open short"):
        build_trade_plan(signal(PositionSide.SHORT), **common)
    with pytest.raises(ValueError, match="daily loss limit"):
        build_trade_plan(
            signal(),
            **common,
            current_daily_loss_fraction=Decimal("0.01"),
        )
    with pytest.raises(ValueError, match="maximum trades"):
        build_trade_plan(signal(), **common, trades_today=4)


def test_policy_rejects_invalid_risk_fraction() -> None:
    with pytest.raises(ValueError, match="risk_fraction"):
        IntradayRiskPolicy(
            risk_fraction=Decimal(1),
            max_daily_loss_fraction=Decimal("0.01"),
            max_drawdown_fraction=Decimal("0.05"),
            max_margin_allocation_fraction=Decimal("0.25"),
            max_leverage=Decimal(1),
            max_trades_per_day=4,
            max_open_positions=2,
            max_holding_bars=12,
        )



def test_range_reversion_requires_neutral_higher_timeframe_and_extreme() -> None:
    bars_15m = make_bars("BTCUSDT", [Decimal(100)] * 59 + [Decimal(95)], minutes=15)
    bars_1h = make_bars("BTCUSDT", [Decimal(100)] * 60, minutes=60)

    proposals = IntradayStrategySuite().evaluate(bars_15m, bars_1h, MarketType.SPOT)

    assert len(proposals) == 1
    assert proposals[0].strategy_id is StrategyId.RANGE_REVERSION
    assert proposals[0].side is PositionSide.LONG
    assert proposals[0].max_holding_bars == 8


def test_trend_pullback_uses_higher_timeframe_bias_and_rsi_recovery() -> None:
    closes = [Decimal(100) + Decimal(index) / Decimal(20) for index in range(46)]
    for delta in [
        Decimal("0.1"), Decimal("-0.1"), Decimal("0.1"), Decimal("-0.1"),
        Decimal("0.1"), Decimal("-0.1"), Decimal("0.1"), Decimal("-0.1"),
        Decimal("0.1"), Decimal("-0.1"), Decimal("-0.1"), Decimal("-0.1"),
        Decimal("0.1"), Decimal("0.2"),
    ]:
        closes.append(closes[-1] + delta)
    bars_15m = make_bars("BTCUSDT", closes, minutes=15)
    bars_1h = make_bars(
        "BTCUSDT",
        [Decimal(100) + Decimal(index) / Decimal(10) for index in range(60)],
        minutes=60,
    )

    proposals = IntradayStrategySuite().evaluate(bars_15m, bars_1h, MarketType.SPOT)

    assert any(item.strategy_id is StrategyId.TREND_PULLBACK for item in proposals)


def test_vwap_reclaim_uses_volume_weighted_cross_and_rsi_confirmation() -> None:
    closes = [Decimal(100) + Decimal(index) / Decimal(50) for index in range(46)]
    for delta in [
        Decimal("0.1"), Decimal("-0.1"), Decimal("0.1"), Decimal("-0.1"),
        Decimal("0.1"), Decimal("-0.1"), Decimal("0.1"), Decimal("-0.1"),
        Decimal("0.1"), Decimal("-0.1"), Decimal("0.1"), Decimal("-0.1"),
        Decimal("-0.2"), Decimal("0.3"),
    ]:
        closes.append(closes[-1] + delta)
    volumes = [Decimal(1000)] * len(closes)
    volumes[-1] = Decimal(1500)
    bars_15m = make_bars("BTCUSDT", closes, minutes=15, volumes=volumes)
    bars_1h = make_bars(
        "BTCUSDT",
        [Decimal(100) + Decimal(index) / Decimal(10) for index in range(60)],
        minutes=60,
    )

    proposals = IntradayStrategySuite().evaluate(bars_15m, bars_1h, MarketType.SPOT)

    assert any(item.strategy_id is StrategyId.VWAP_RECLAIM for item in proposals)



def test_risk_policy_enforces_hard_ceiling_values() -> None:
    with pytest.raises(ValueError, match="risk_fraction cannot exceed 0.5%"):
        IntradayRiskPolicy(
            risk_fraction=Decimal("0.006"),
            max_daily_loss_fraction=Decimal("0.01"),
            max_drawdown_fraction=Decimal("0.05"),
            max_margin_allocation_fraction=Decimal("0.25"),
            max_leverage=Decimal(2),
            max_trades_per_day=4,
            max_open_positions=2,
            max_holding_bars=12,
        )
    with pytest.raises(ValueError, match="max_leverage must be between 1x and 2x"):
        IntradayRiskPolicy(
            risk_fraction=Decimal("0.0025"),
            max_daily_loss_fraction=Decimal("0.01"),
            max_drawdown_fraction=Decimal("0.05"),
            max_margin_allocation_fraction=Decimal("0.25"),
            max_leverage=Decimal(3),
            max_trades_per_day=4,
            max_open_positions=2,
            max_holding_bars=12,
        )


def test_trade_plan_rounds_protective_prices_to_venue_tick() -> None:
    plan = build_trade_plan(
        signal(),
        entry_price=Decimal("100.03"),
        equity=Decimal(10000),
        market_type=MarketType.SPOT,
        policy=IntradayRiskPolicy(
            risk_fraction=Decimal("0.0025"),
            max_daily_loss_fraction=Decimal("0.01"),
            max_drawdown_fraction=Decimal("0.05"),
            max_margin_allocation_fraction=Decimal("0.25"),
            max_leverage=Decimal(1),
            max_trades_per_day=4,
            max_open_positions=2,
            max_holding_bars=12,
        ),
        fee_rate=Decimal("0.001"),
        slippage_rate=Decimal("0.0005"),
        lot_step=Decimal("0.001"),
        tick_size=Decimal("0.1"),
    )
    assert plan.stop_loss == Decimal("98.5")
    assert plan.take_profit == Decimal("103.1")



def test_risk_budget_shrinks_to_remaining_daily_loss_headroom() -> None:
    plan = build_trade_plan(
        signal(),
        entry_price=Decimal(100),
        equity=Decimal(10000),
        market_type=MarketType.SPOT,
        policy=spot_policy(),
        fee_rate=Decimal("0.001"),
        slippage_rate=Decimal("0.0005"),
        lot_step=Decimal("0.001"),
        tick_size=Decimal("0.1"),
        current_daily_loss_fraction=Decimal("0.009"),
    )

    assert plan.risk_budget == Decimal(10)
    assert plan.estimated_risk <= plan.risk_budget


def test_risk_budget_shrinks_to_remaining_drawdown_headroom() -> None:
    plan = build_trade_plan(
        signal(),
        entry_price=Decimal(100),
        equity=Decimal(10000),
        market_type=MarketType.SPOT,
        policy=spot_policy(),
        fee_rate=Decimal("0.001"),
        slippage_rate=Decimal("0.0005"),
        lot_step=Decimal("0.001"),
        tick_size=Decimal("0.1"),
        current_drawdown_fraction=Decimal("0.049"),
    )

    assert plan.risk_budget == Decimal(10)
    assert plan.estimated_risk <= plan.risk_budget



def test_wilder_adx_distinguishes_directional_and_flat_regimes() -> None:
    uptrend = make_bars(
        "BTCUSDT",
        [Decimal(100) + Decimal(index) / Decimal(10) for index in range(60)],
        minutes=60,
    )
    flat = make_bars("BTCUSDT", [Decimal(100)] * 60, minutes=60)

    trend_values = _adx(uptrend, IntradayParameters().adx_period)
    flat_values = _adx(flat, IntradayParameters().adx_period)

    assert trend_values is not None
    assert trend_values[0] >= Decimal(20)
    assert trend_values[1] > trend_values[2]
    assert flat_values is not None
    assert flat_values[0] == Decimal(0)
    assert _adx(uptrend[:20], IntradayParameters().adx_period) is None
