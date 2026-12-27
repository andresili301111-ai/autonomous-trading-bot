"""Conservative OHLCV backtester for the deterministic intraday research suite.

Spot-only by design. Futures need a separate margin, funding, liquidation and
position-mode simulation before their proposals can be backtested credibly.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from typing import Protocol

from autotrader.contracts import Bar
from autotrader.intraday import (
    IntradayRiskPolicy,
    IntradayStrategySuite,
    MarketType,
    PositionSide,
    SignalProposal,
    StrategyId,
    TradePlan,
    build_trade_plan,
)

ZERO = Decimal(0)
ONE = Decimal(1)


class StrategySuite(Protocol):
    parameters: object

    def select_one(
        self,
        bars_15m: Sequence[Bar],
        bars_1h: Sequence[Bar],
        market_type: MarketType,
    ) -> SignalProposal | None: ...


@dataclass(frozen=True, slots=True)
class IntradayBacktestConfig:
    initial_equity: Decimal
    fee_rate: Decimal
    slippage_rate: Decimal
    lot_step: Decimal
    tick_size: Decimal
    max_order_notional: Decimal
    min_quantity: Decimal
    min_notional: Decimal
    risk_policy: IntradayRiskPolicy
    max_participation_rate: Decimal | None = None

    def __post_init__(self) -> None:
        for name in ("initial_equity", "lot_step", "tick_size", "max_order_notional", "min_quantity", "min_notional"):
            value = getattr(self, name)
            if not isinstance(value, Decimal) or not value.is_finite() or value <= ZERO:
                raise ValueError(f"{name} must be a finite positive Decimal")
        for name in ("fee_rate", "slippage_rate"):
            value = getattr(self, name)
            if (
                not isinstance(value, Decimal)
                or not value.is_finite()
                or not ZERO <= value < ONE
            ):
                raise ValueError(f"{name} must be a finite Decimal in [0, 1)")
        if not isinstance(self.risk_policy, IntradayRiskPolicy):
            raise TypeError("risk_policy must be IntradayRiskPolicy")
        if self.max_participation_rate is not None:
            value = self.max_participation_rate
            if (
                not isinstance(value, Decimal)
                or not value.is_finite()
                or not ZERO < value <= ONE
            ):
                raise ValueError("max_participation_rate must be in (0, 1]")


@dataclass(frozen=True, slots=True)
class IntradayClosedTrade:
    symbol: str
    strategy_id: StrategyId
    side: PositionSide
    quantity: Decimal
    entry_price: Decimal
    exit_price: Decimal
    entry_timestamp: datetime
    exit_timestamp: datetime
    gross_pnl: Decimal
    fees: Decimal
    net_pnl: Decimal
    exit_reason: str


@dataclass(frozen=True, slots=True)
class IntradayEquityPoint:
    timestamp: datetime
    cash: Decimal
    position_quantity: Decimal
    close_price: Decimal
    equity: Decimal


@dataclass(frozen=True, slots=True)
class IntradayBacktestMetrics:
    initial_equity: Decimal
    final_equity: Decimal
    net_profit: Decimal
    total_return: Decimal
    max_drawdown: Decimal
    closed_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: Decimal
    profit_factor: Decimal | None
    expectancy: Decimal | None


@dataclass(frozen=True, slots=True)
class IntradayBacktestResult:
    trades: tuple[IntradayClosedTrade, ...]
    equity_curve: tuple[IntradayEquityPoint, ...]
    metrics: IntradayBacktestMetrics
    unfilled_entry_signals: int


@dataclass(slots=True)
class _OpenPosition:
    plan: TradePlan
    strategy_id: StrategyId
    side: PositionSide
    quantity: Decimal
    entry_price: Decimal
    entry_fee: Decimal
    entry_timestamp: datetime
    entry_index: int


def _validate_bars(bars: Sequence[Bar], name: str) -> str:
    if not bars:
        raise ValueError(f"{name} must not be empty")
    symbol = bars[0].symbol
    previous: datetime | None = None
    for bar in bars:
        if bar.symbol != symbol:
            raise ValueError(f"{name} must contain one symbol")
        if bar.timestamp.tzinfo is None or bar.timestamp.utcoffset() is None:
            raise ValueError(f"{name} timestamps must be timezone-aware")
        if previous is not None and bar.timestamp <= previous:
            raise ValueError(f"{name} timestamps must be strictly increasing")
        if min(bar.open, bar.high, bar.low, bar.close) <= ZERO:
            raise ValueError(f"{name} prices must be positive")
        if bar.volume < ZERO:
            raise ValueError(f"{name} volume must be non-negative")
        previous = bar.timestamp
    return symbol


def _floor_step(value: Decimal, step: Decimal) -> Decimal:
    return (value / step).to_integral_value(rounding=ROUND_FLOOR) * step


def _ceil_step(value: Decimal, step: Decimal) -> Decimal:
    return (value / step).to_integral_value(rounding=ROUND_CEILING) * step


class IntradayBacktestEngine:
    """Single-symbol Spot simulator with next-bar-open entries and bracket exits.

    Candle timestamps are interpreted as candle-close times. Only 1h candles
    whose close timestamp is <= the current 15m close are passed to the suite.
    If both stop and target are touched within one candle, stop-loss wins.
    """

    def __init__(
        self,
        config: IntradayBacktestConfig,
        suite: StrategySuite | None = None,
    ) -> None:
        self.config = config
        self.suite = suite or IntradayStrategySuite()

    def run(
        self,
        bars_15m: Sequence[Bar],
        bars_1h: Sequence[Bar],
        market_type: MarketType = MarketType.SPOT,
    ) -> IntradayBacktestResult:
        if market_type is not MarketType.SPOT:
            raise NotImplementedError(
                "Futures backtesting requires funding, margin, liquidation and position-mode models"
            )
        symbol = _validate_bars(bars_15m, "15m bars")
        higher_symbol = _validate_bars(bars_1h, "1h bars")
        if symbol != higher_symbol:
            raise ValueError("15m and 1h bars must refer to the same symbol")
        if len(bars_15m) < 2:
            raise ValueError("at least two 15m bars are required")

        cash = self.config.initial_equity
        peak_equity = cash
        day_start_equity = cash
        current_day: date | None = None
        trades_today = 0
        pending_entry: SignalProposal | None = None
        pending_time_exit = False
        position: _OpenPosition | None = None
        trades: list[IntradayClosedTrade] = []
        curve: list[IntradayEquityPoint] = []
        unfilled_signals = 0
        max_drawdown = ZERO

        parameters = getattr(self.suite, "parameters", None)
        slow_period = getattr(parameters, "trend_slow_period", 50)
        breakout_period = getattr(parameters, "breakout_period", 20)
        vwap_period = getattr(parameters, "vwap_period", 32)
        range_period = getattr(parameters, "range_period", 20)
        atr_period = getattr(parameters, "atr_period", 14)
        minimum_15m = max(
            slow_period + 4,
            breakout_period + 1,
            vwap_period + 1,
            range_period + 1,
            atr_period + 1,
            getattr(parameters, "adx_period", 14) * 2 + 1,
        )
        minimum_1h = max(
            slow_period + 4,
            getattr(parameters, "adx_period", 14) * 2 + 1,
        )
        # EMA(50) initialization bias decays substantially over ~5 periods.
        # Keep a bounded rolling window rather than rescanning the entire
        # history on every candle (which would make a 180-day test quadratic).
        lookback_15m = max(minimum_15m, slow_period * 5)
        lookback_1h = max(minimum_1h, slow_period * 5)
        h1_cursor = 0

        def close_position(
            open_position: _OpenPosition,
            bar: Bar,
            base_exit_price: Decimal,
            reason: str,
        ) -> None:
            nonlocal cash, position
            exit_price = _floor_step(
                base_exit_price * (ONE - self.config.slippage_rate), self.config.tick_size
            )
            exit_fee = exit_price * open_position.quantity * self.config.fee_rate
            gross_pnl = (exit_price - open_position.entry_price) * open_position.quantity
            total_fees = open_position.entry_fee + exit_fee
            net_pnl = gross_pnl - total_fees
            cash += exit_price * open_position.quantity - exit_fee
            trades.append(
                IntradayClosedTrade(
                    symbol=symbol,
                    strategy_id=open_position.strategy_id,
                    side=open_position.side,
                    quantity=open_position.quantity,
                    entry_price=open_position.entry_price,
                    exit_price=exit_price,
                    entry_timestamp=open_position.entry_timestamp,
                    exit_timestamp=bar.timestamp,
                    gross_pnl=gross_pnl,
                    fees=total_fees,
                    net_pnl=net_pnl,
                    exit_reason=reason,
                )
            )
            position = None

        for index, bar in enumerate(bars_15m):
            while (
                h1_cursor < len(bars_1h)
                and bars_1h[h1_cursor].timestamp <= bar.timestamp
            ):
                h1_cursor += 1
            bar_day = bar.timestamp.astimezone(timezone.utc).date()
            if current_day != bar_day:
                current_day = bar_day
                equity_at_open = cash + (
                    position.quantity * bar.open if position is not None else ZERO
                )
                day_start_equity = max(equity_at_open, ZERO)
                trades_today = 0

            # An exit scheduled by the preceding completed candle is a market
            # exit at this candle's open. A gap through the stop is classified
            # as a stop-loss and receives the worse opening price.
            if position is not None:
                stop = position.plan.stop_loss
                target = position.plan.take_profit
                if bar.open <= stop:
                    close_position(position, bar, bar.open, "stop_loss")
                    pending_time_exit = False
                elif bar.open >= target:
                    close_position(position, bar, bar.open, "take_profit")
                    pending_time_exit = False
                elif pending_time_exit:
                    close_position(position, bar, bar.open, "time_stop")
                    pending_time_exit = False
                else:
                    stop_hit = bar.low <= stop
                    target_hit = bar.high >= target
                    if stop_hit:
                        # Conservative ordering when OHLC data cannot reveal
                        # which protective leg traded first.
                        close_position(position, bar, stop, "stop_loss")
                    elif target_hit:
                        close_position(position, bar, target, "take_profit")
                    pending_time_exit = False

            # Fill the prior candle's signal at this candle's open. Risk is
            # recalculated from the actual simulated fill reference.
            if pending_entry is not None and position is None:
                entry_price = _ceil_step(
                    bar.open * (ONE + self.config.slippage_rate), self.config.tick_size
                )
                equity_before_entry = cash
                daily_loss = (
                    max(ZERO, (day_start_equity - equity_before_entry) / day_start_equity)
                    if day_start_equity > ZERO
                    else ONE
                )
                drawdown = (
                    max(ZERO, (peak_equity - equity_before_entry) / peak_equity)
                    if peak_equity > ZERO
                    else ONE
                )
                try:
                    plan = build_trade_plan(
                        pending_entry,
                        entry_price=entry_price,
                        equity=equity_before_entry,
                        market_type=MarketType.SPOT,
                        policy=self.config.risk_policy,
                        fee_rate=self.config.fee_rate,
                        slippage_rate=self.config.slippage_rate,
                        lot_step=self.config.lot_step,
                        tick_size=self.config.tick_size,
                        current_daily_loss_fraction=daily_loss,
                        current_drawdown_fraction=drawdown,
                        trades_today=trades_today,
                        open_positions=0,
                    )
                    quantity = plan.quantity
                    if self.config.max_participation_rate is not None:
                        volume_cap = _floor_step(
                            bar.volume * self.config.max_participation_rate,
                            self.config.lot_step,
                        )
                        quantity = min(quantity, volume_cap)
                    cash_cap = _floor_step(
                        cash / (entry_price * (ONE + self.config.fee_rate)),
                        self.config.lot_step,
                    )
                    order_budget_cap = _floor_step(
                        self.config.max_order_notional / entry_price,
                        self.config.lot_step,
                    )
                    quantity = min(quantity, cash_cap, order_budget_cap)
                    if (
                        quantity < self.config.min_quantity
                        or quantity * entry_price < self.config.min_notional
                    ):
                        quantity = ZERO
                    if quantity > ZERO:
                        entry_fee = entry_price * quantity * self.config.fee_rate
                        cash -= entry_price * quantity + entry_fee
                        position = _OpenPosition(
                            plan=plan,
                            strategy_id=pending_entry.strategy_id,
                            side=PositionSide.LONG,
                            quantity=quantity,
                            entry_price=entry_price,
                            entry_fee=entry_fee,
                            entry_timestamp=bar.timestamp,
                            entry_index=index,
                        )
                        trades_today += 1
                    else:
                        unfilled_signals += 1
                except ValueError:
                    # Risk gates, minimum lot sizing and cash constraints reject
                    # the entry. No synthetic order or fill is created.
                    unfilled_signals += 1
                pending_entry = None

            # The entry may have filled at this bar's open, so this same bar's
            # high/low is checked against the newly attached protective bracket.
            if position is not None:
                stop = position.plan.stop_loss
                target = position.plan.take_profit
                stop_hit = bar.low <= stop
                target_hit = bar.high >= target
                if stop_hit:
                    close_position(position, bar, stop, "stop_loss")
                    pending_time_exit = False
                elif target_hit:
                    close_position(position, bar, target, "take_profit")
                    pending_time_exit = False
                elif index - position.entry_index + 1 >= position.plan.max_holding_bars:
                    pending_time_exit = True

            equity = cash + (position.quantity * bar.close if position is not None else ZERO)
            peak_equity = max(peak_equity, equity)
            if peak_equity > ZERO:
                max_drawdown = max(max_drawdown, (peak_equity - equity) / peak_equity)
            curve.append(
                IntradayEquityPoint(
                    timestamp=bar.timestamp,
                    cash=cash,
                    position_quantity=position.quantity if position is not None else ZERO,
                    close_price=bar.close,
                    equity=equity,
                )
            )

            # Signals are calculated only after the current 15m candle closes.
            # Future 1h bars are excluded even when the caller supplied them.
            if position is None and pending_entry is None and index + 1 < len(bars_15m):
                prefix_start = max(0, index + 1 - lookback_15m)
                window_15m = bars_15m[prefix_start : index + 1]
                if h1_cursor >= minimum_1h and len(window_15m) >= minimum_15m:
                    h1_start = max(0, h1_cursor - lookback_1h)
                    window_1h = bars_1h[h1_start:h1_cursor]
                    pending_entry = self.suite.select_one(
                        window_15m, window_1h, MarketType.SPOT
                    )

        # Close any remaining Spot inventory at the final close so the reported
        # final equity includes a realized, fee-adjusted result.
        if position is not None:
            final_bar = bars_15m[-1]
            close_position(position, final_bar, final_bar.close, "end_of_test")
            if curve:
                last = curve[-1]
                curve[-1] = IntradayEquityPoint(
                    timestamp=last.timestamp,
                    cash=cash,
                    position_quantity=ZERO,
                    close_price=last.close_price,
                    equity=cash,
                )
            if peak_equity > ZERO:
                max_drawdown = max(max_drawdown, (peak_equity - cash) / peak_equity)

        final_equity = cash
        net_profit = final_equity - self.config.initial_equity
        total_return = net_profit / self.config.initial_equity
        wins = [trade.net_pnl for trade in trades if trade.net_pnl > ZERO]
        losses = [trade.net_pnl for trade in trades if trade.net_pnl < ZERO]
        winning_count = len(wins)
        losing_count = len(losses)
        count = len(trades)
        win_rate = Decimal(winning_count) / Decimal(count) if count else ZERO
        profit_factor = (
            sum(wins, ZERO) / abs(sum(losses, ZERO)) if losses else None
        )
        expectancy = sum((trade.net_pnl for trade in trades), ZERO) / Decimal(count) if count else None
        metrics = IntradayBacktestMetrics(
            initial_equity=self.config.initial_equity,
            final_equity=final_equity,
            net_profit=net_profit,
            total_return=total_return,
            max_drawdown=max_drawdown,
            closed_trades=count,
            winning_trades=winning_count,
            losing_trades=losing_count,
            win_rate=win_rate,
            profit_factor=profit_factor,
            expectancy=expectancy,
        )
        return IntradayBacktestResult(
            trades=tuple(trades),
            equity_curve=tuple(curve),
            metrics=metrics,
            unfilled_entry_signals=unfilled_signals,
        )
