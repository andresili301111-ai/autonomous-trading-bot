"""Pure, deterministic strategy implementations."""

from __future__ import annotations

from decimal import Decimal
from typing import Sequence

from trading_bot.domain import OHLCVBar


class SMACrossoverStrategy:
    """Long/flat moving-average crossover strategy for research and tests.

    A signal is calculated only from bars supplied in history. The simulator
    is responsible for executing that signal no earlier than the next bar.
    """

    def __init__(self, fast_period: int = 10, slow_period: int = 30) -> None:
        if fast_period < 1 or slow_period < 2:
            raise ValueError("periods must be positive and slow_period must be >= 2")
        if fast_period >= slow_period:
            raise ValueError("fast_period must be smaller than slow_period")
        self.fast_period = fast_period
        self.slow_period = slow_period

    def target_weight(self, history: Sequence[OHLCVBar]) -> Decimal:
        if len(history) < self.slow_period:
            return Decimal("0")

        closes = [bar.close for bar in history[-self.slow_period :]]
        fast = sum(closes[-self.fast_period :], Decimal("0")) / self.fast_period
        slow = sum(closes, Decimal("0")) / self.slow_period
        return Decimal("1") if fast > slow else Decimal("0")
