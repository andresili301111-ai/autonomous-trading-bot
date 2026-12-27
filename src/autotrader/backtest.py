"""Deterministic, long-only historical backtesting.

Signals generated after a bar close are filled no earlier than the next bar open.
This module is a research simulator only: it never connects to a broker.
"""
from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from autotrader.contracts import Bar, OrderIntent, Side, Strategy

ZERO = Decimal(0)
ONE = Decimal(1)


@dataclass(frozen=True, slots=True)
class BacktestConfig:
    initial_cash: Decimal = Decimal(10000)
    fee_rate: Decimal = Decimal("0.001")
    slippage_rate: Decimal = Decimal("0.0005")
    max_participation_rate: Decimal | None = None

    def __post_init__(self) -> None:
        decimal_fields = ("initial_cash", "fee_rate", "slippage_rate")
        if any(not isinstance(getattr(self, name), Decimal) for name in decimal_fields):
            raise TypeError("initial_cash, fee_rate and slippage_rate must be Decimal values")
        if not self.initial_cash.is_finite() or self.initial_cash <= ZERO:
            raise ValueError("initial_cash must be finite and positive")
        if not self.fee_rate.is_finite() or not ZERO <= self.fee_rate < ONE:
            raise ValueError("fee_rate must be finite and in [0, 1)")
        if not self.slippage_rate.is_finite() or not ZERO <= self.slippage_rate < ONE:
            raise ValueError("slippage_rate must be finite and in [0, 1)")
        if self.max_participation_rate is not None and not isinstance(
            self.max_participation_rate, Decimal
        ):
            raise TypeError("max_participation_rate must be a Decimal value")
        if self.max_participation_rate is not None and (
            not self.max_participation_rate.is_finite()
            or not ZERO < self.max_participation_rate <= ONE
        ):
            raise ValueError("max_participation_rate must be finite and in (0, 1]")


@dataclass(frozen=True, slots=True)
class Fill:
    timestamp: datetime
    symbol: str
    side: Side
    quantity: Decimal
    price: Decimal
    fee: Decimal
    reason: str


@dataclass(frozen=True, slots=True)
class ClosedTrade:
    symbol: str
    quantity: Decimal
    entry_price: Decimal
    exit_price: Decimal
    net_pnl: Decimal
    entry_timestamp: datetime
    exit_timestamp: datetime


@dataclass(frozen=True, slots=True)
class EquityPoint:
    timestamp: datetime
    cash: Decimal
    position_quantity: Decimal
    close_price: Decimal
    equity: Decimal


@dataclass(frozen=True, slots=True)
class BacktestMetrics:
    initial_cash: Decimal
    final_equity: Decimal
    net_profit: Decimal
    total_return: Decimal
    max_drawdown: Decimal
    closed_trades: int
    winning_trades: int
    losing_trades: int
    breakeven_trades: int
    win_rate: Decimal
    profit_factor: Decimal | None
    average_win: Decimal | None
    average_loss: Decimal | None
    expectancy: Decimal | None
    break_even_win_rate: Decimal | None
    payoff_ratio: Decimal | None


@dataclass(frozen=True, slots=True)
class BacktestResult:
    fills: tuple[Fill, ...]
    closed_trades: tuple[ClosedTrade, ...]
    equity_curve: tuple[EquityPoint, ...]
    pending_orders: tuple[OrderIntent, ...]
    metrics: BacktestMetrics


@dataclass(slots=True)
class _Lot:
    quantity: Decimal
    entry_price: Decimal
    entry_fee_per_unit: Decimal
    timestamp: datetime


class BacktestEngine:
    """Single-symbol, long-only engine with next-bar-open market fills."""

    def __init__(self, config: BacktestConfig | None = None) -> None:
        self.config = config or BacktestConfig()

    def run(self, strategy: Strategy, bars: Sequence[Bar]) -> BacktestResult:
        if not bars:
            raise ValueError("at least one bar is required")
        symbol = bars[0].symbol
        previous_timestamp = None
        for bar in bars:
            if bar.symbol != symbol:
                raise ValueError("one symbol per backtest is supported")
            if bar.open <= ZERO or bar.close <= ZERO:
                raise ValueError("backtest open and close prices must be positive")
            if previous_timestamp is not None and bar.timestamp <= previous_timestamp:
                raise ValueError("bars must be strictly increasing by timestamp")
            previous_timestamp = bar.timestamp

        cash = self.config.initial_cash
        lots: deque[_Lot] = deque()
        pending: list[OrderIntent] = []
        fills: list[Fill] = []
        closed: list[ClosedTrade] = []
        curve: list[EquityPoint] = []

        for bar in bars:
            remaining_volume = (
                None
                if self.config.max_participation_rate is None
                else bar.volume * self.config.max_participation_rate
            )
            next_pending: list[OrderIntent] = []
            for intent in pending:
                if intent.symbol != symbol:
                    raise ValueError(
                        f"strategy emitted intent for unexpected symbol: {intent.symbol}"
                    )

                fill_price = (
                    bar.open * (ONE + self.config.slippage_rate)
                    if intent.side is Side.BUY
                    else bar.open * (ONE - self.config.slippage_rate)
                )
                volume_available_quantity = intent.quantity
                if remaining_volume is not None:
                    volume_available_quantity = min(volume_available_quantity, remaining_volume)
                fill_quantity = volume_available_quantity
                cash_limited = False

                if intent.side is Side.BUY:
                    unit_cost = fill_price * (ONE + self.config.fee_rate)
                    affordable_quantity = cash / unit_cost
                    if affordable_quantity < fill_quantity:
                        fill_quantity = affordable_quantity
                        cash_limited = True
                    if fill_quantity > ZERO:
                        fee = fill_price * fill_quantity * self.config.fee_rate
                        cash -= fill_price * fill_quantity + fee
                        lots.append(
                            _Lot(
                                quantity=fill_quantity,
                                entry_price=fill_price,
                                entry_fee_per_unit=fee / fill_quantity,
                                timestamp=bar.timestamp,
                            )
                        )
                    else:
                        fee = ZERO
                else:
                    available = sum((lot.quantity for lot in lots), ZERO)
                    if intent.quantity > available:
                        raise ValueError(
                            "sell intent exceeds available long position; "
                            "the backtest will not silently discard an invalid exit"
                        )
                    if fill_quantity > ZERO:
                        fee = fill_price * fill_quantity * self.config.fee_rate
                        cash += fill_price * fill_quantity - fee
                        remaining = fill_quantity
                        while remaining > ZERO:
                            lot = lots[0]
                            closed_quantity = min(remaining, lot.quantity)
                            allocated_entry_fee = lot.entry_fee_per_unit * closed_quantity
                            allocated_exit_fee = fee * closed_quantity / fill_quantity
                            net_pnl = (
                                (fill_price - lot.entry_price) * closed_quantity
                                - allocated_entry_fee
                                - allocated_exit_fee
                            )
                            closed.append(
                                ClosedTrade(
                                    symbol=symbol,
                                    quantity=closed_quantity,
                                    entry_price=lot.entry_price,
                                    exit_price=fill_price,
                                    net_pnl=net_pnl,
                                    entry_timestamp=lot.timestamp,
                                    exit_timestamp=bar.timestamp,
                                )
                            )
                            lot.quantity -= closed_quantity
                            remaining -= closed_quantity
                            if lot.quantity == ZERO:
                                lots.popleft()
                    else:
                        fee = ZERO

                if fill_quantity > ZERO:
                    fill = Fill(
                        timestamp=bar.timestamp,
                        symbol=symbol,
                        side=intent.side,
                        quantity=fill_quantity,
                        price=fill_price,
                        fee=fee,
                        reason=intent.reason,
                    )
                    fills.append(fill)
                    on_fill = getattr(strategy, "on_fill", None)
                    if callable(on_fill):
                        on_fill(fill)
                    if remaining_volume is not None:
                        remaining_volume -= fill_quantity

                unfilled_quantity = intent.quantity - fill_quantity
                if unfilled_quantity > ZERO and not cash_limited:
                    next_pending.append(
                        OrderIntent(
                            symbol=intent.symbol,
                            side=intent.side,
                            quantity=unfilled_quantity,
                            reason=intent.reason,
                        )
                    )
            pending = next_pending

            position_quantity = sum((lot.quantity for lot in lots), ZERO)
            equity = cash + position_quantity * bar.close
            curve.append(
                EquityPoint(
                    timestamp=bar.timestamp,
                    cash=cash,
                    position_quantity=position_quantity,
                    close_price=bar.close,
                    equity=equity,
                )
            )
            pending.extend(strategy.on_bar(bar))

        metrics = self._metrics(self.config.initial_cash, curve, closed)
        return BacktestResult(
            tuple(fills), tuple(closed), tuple(curve), tuple(pending), metrics
        )

    @staticmethod
    def _metrics(
        initial_cash: Decimal,
        curve: Sequence[EquityPoint],
        trades: Sequence[ClosedTrade],
    ) -> BacktestMetrics:
        final_equity = curve[-1].equity
        peak = initial_cash
        max_drawdown = ZERO
        for point in curve:
            peak = max(peak, point.equity)
            if peak > ZERO:
                max_drawdown = max(max_drawdown, (peak - point.equity) / peak)

        winners = [trade.net_pnl for trade in trades if trade.net_pnl > ZERO]
        losers = [trade.net_pnl for trade in trades if trade.net_pnl < ZERO]
        breakeven_count = sum(1 for trade in trades if trade.net_pnl == ZERO)
        gross_profit = sum(winners, ZERO)
        gross_loss = -sum(losers, ZERO)
        classified_trades = len(winners) + len(losers)
        win_rate = (
            Decimal(len(winners)) / Decimal(classified_trades)
            if classified_trades else ZERO
        )
        average_win = gross_profit / Decimal(len(winners)) if winners else None
        average_loss = gross_loss / Decimal(len(losers)) if losers else None
        profit_factor = gross_profit / gross_loss if gross_loss > ZERO else None
        expectancy = None
        break_even_win_rate = None
        payoff_ratio = None
        if average_win is not None and average_loss is not None:
            expectancy = win_rate * average_win - (ONE - win_rate) * average_loss
            average_total = average_win + average_loss
            if average_total > ZERO:
                break_even_win_rate = average_loss / average_total
            if average_loss > ZERO:
                payoff_ratio = average_win / average_loss

        return BacktestMetrics(
            initial_cash=initial_cash,
            final_equity=final_equity,
            net_profit=final_equity - initial_cash,
            total_return=(final_equity - initial_cash) / initial_cash,
            max_drawdown=max_drawdown,
            closed_trades=len(trades),
            winning_trades=len(winners),
            losing_trades=len(losers),
            breakeven_trades=breakeven_count,
            win_rate=win_rate,
            profit_factor=profit_factor,
            average_win=average_win,
            average_loss=average_loss,
            expectancy=expectancy,
            break_even_win_rate=break_even_win_rate,
            payoff_ratio=payoff_ratio,
        )
