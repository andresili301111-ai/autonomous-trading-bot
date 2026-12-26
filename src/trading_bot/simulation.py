"""Deterministic single-instrument long/flat backtesting."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Sequence

from trading_bot.domain import OHLCVBar
from trading_bot.ports import Strategy


@dataclass(frozen=True, slots=True)
class BacktestConfig:
    initial_cash: Decimal = Decimal("10000")
    fee_rate: Decimal = Decimal("0.001")
    slippage_rate: Decimal = Decimal("0.0005")

    def __post_init__(self) -> None:
        if not self.initial_cash.is_finite() or self.initial_cash <= 0:
            raise ValueError("initial_cash must be finite and greater than zero")
        if not self.fee_rate.is_finite() or not Decimal("0") <= self.fee_rate < Decimal("1"):
            raise ValueError("fee_rate must be in [0, 1)")
        if (
            not self.slippage_rate.is_finite()
            or not Decimal("0") <= self.slippage_rate < Decimal("1")
        ):
            raise ValueError("slippage_rate must be in [0, 1)")


@dataclass(frozen=True, slots=True)
class EquityPoint:
    timestamp: datetime
    cash: Decimal
    units: Decimal
    close: Decimal
    equity: Decimal


@dataclass(frozen=True, slots=True)
class BacktestResult:
    initial_equity: Decimal
    final_equity: Decimal
    total_return: Decimal
    max_drawdown: Decimal
    trade_count: int
    equity_curve: tuple[EquityPoint, ...]


class BacktestEngine:
    """A small OHLCV simulator, not a live execution engine.

    Decisions made after bar i are filled at bar i+1 open. Market orders pay
    adverse proportional slippage and fees. The simulator assumes complete
    fills and does not model queue priority, partial fills, latency, funding,
    borrow, market impact, or exchange outages.
    """

    def __init__(self, config: BacktestConfig | None = None) -> None:
        self.config = config or BacktestConfig()

    @property
    def engine_name(self) -> str:
        return "internal-ohlcv"

    def run(self, bars: Sequence[OHLCVBar], strategy: Strategy) -> BacktestResult:
        if len(bars) < 2:
            raise ValueError("at least two bars are required")
        self._validate_bars(bars)

        cash = self.config.initial_cash
        units = Decimal("0")
        trades = 0
        curve: list[EquityPoint] = []
        history: list[OHLCVBar] = []

        for index, bar in enumerate(bars):
            history.append(bar)
            equity = cash + units * bar.close
            curve.append(
                EquityPoint(
                    timestamp=bar.timestamp,
                    cash=cash,
                    units=units,
                    close=bar.close,
                    equity=equity,
                )
            )

            if index == len(bars) - 1:
                continue

            weight = Decimal(str(strategy.target_weight(tuple(history))))
            if not weight.is_finite() or not Decimal("0") <= weight <= Decimal("1"):
                raise ValueError("strategy target_weight must be finite and in [0, 1]")

            next_bar = bars[index + 1]
            open_equity = cash + units * next_bar.open
            target_units = (open_equity * weight) / next_bar.open
            quantity_delta = target_units - units
            if quantity_delta == 0:
                continue

            if quantity_delta > 0:
                # Never spend more cash than is available after entry costs.
                entry_cost_factor = (
                    (Decimal("1") + self.config.slippage_rate)
                    * (Decimal("1") + self.config.fee_rate)
                )
                affordable_delta = cash / (next_bar.open * entry_cost_factor)
                quantity_delta = min(quantity_delta, affordable_delta)
                if quantity_delta <= 0:
                    continue
                fill_price = next_bar.open * (Decimal("1") + self.config.slippage_rate)
            else:
                fill_price = next_bar.open * (Decimal("1") - self.config.slippage_rate)

            notional = abs(quantity_delta * fill_price)
            fee = notional * self.config.fee_rate
            cash -= quantity_delta * fill_price + fee
            units += quantity_delta
            trades += 1

        equities = [point.equity for point in curve]
        peak = equities[0]
        max_drawdown = Decimal("0")
        for value in equities:
            peak = max(peak, value)
            if peak > 0:
                max_drawdown = max(max_drawdown, (peak - value) / peak)

        final_equity = curve[-1].equity
        return BacktestResult(
            initial_equity=self.config.initial_cash,
            final_equity=final_equity,
            total_return=(final_equity / self.config.initial_cash) - Decimal("1"),
            max_drawdown=max_drawdown,
            trade_count=trades,
            equity_curve=tuple(curve),
        )

    @staticmethod
    def _validate_bars(bars: Sequence[OHLCVBar]) -> None:
        instrument = bars[0].instrument
        interval = bars[0].interval
        previous_timestamp = None
        for bar in bars:
            if bar.instrument != instrument:
                raise ValueError("all bars must belong to the same instrument")
            if bar.interval != interval:
                raise ValueError("all bars must use the same interval")
            if previous_timestamp is not None and bar.timestamp <= previous_timestamp:
                raise ValueError("bars must be strictly ordered by timestamp")
            previous_timestamp = bar.timestamp
