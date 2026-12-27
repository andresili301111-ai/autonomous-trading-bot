"""Small example strategies used for research and tests."""
from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from decimal import Decimal

from autotrader.contracts import Bar, OrderIntent, Side


class MovingAverageCross:
    """Long-only moving-average crossover with quantity-aware fill accounting."""

    def __init__(
        self,
        symbol: str,
        fast_period: int = 5,
        slow_period: int = 20,
        quantity: Decimal = Decimal(1),
    ) -> None:
        if fast_period < 1 or slow_period < 2:
            raise ValueError("moving-average periods must be positive")
        if fast_period >= slow_period:
            raise ValueError("fast_period must be smaller than slow_period")
        if not quantity.is_finite() or quantity <= 0:
            raise ValueError("quantity must be finite and positive")
        self.symbol = symbol
        self.fast_period = fast_period
        self.slow_period = slow_period
        self.quantity = quantity
        self._closes: deque[Decimal] = deque(maxlen=slow_period)
        self._previous_fast: Decimal | None = None
        self._previous_slow: Decimal | None = None
        self._position_quantity = Decimal(0)

    def on_bar(self, bar: Bar) -> Sequence[OrderIntent]:
        if bar.symbol != self.symbol:
            raise ValueError(f"expected {self.symbol}, received {bar.symbol}")
        self._closes.append(bar.close)
        if len(self._closes) < self.slow_period:
            return ()
        values = tuple(self._closes)
        fast = sum(values[-self.fast_period :], Decimal(0)) / self.fast_period
        slow = sum(values, Decimal(0)) / self.slow_period
        intents: list[OrderIntent] = []
        if self._previous_fast is not None and self._previous_slow is not None:
            crossed_up = self._previous_fast <= self._previous_slow and fast > slow
            crossed_down = self._previous_fast >= self._previous_slow and fast < slow
            if crossed_up and self._position_quantity == 0:
                intents.append(OrderIntent(self.symbol, Side.BUY, self.quantity, "SMA bullish crossover"))
            elif crossed_down and self._position_quantity > 0:
                intents.append(OrderIntent(self.symbol, Side.SELL,
                                           min(self.quantity, self._position_quantity),
                                           "SMA bearish crossover"))
        self._previous_fast = fast
        self._previous_slow = slow
        return tuple(intents)

    def on_fill(self, fill: object) -> None:
        """Update held quantity from actual fill quantity, including partial fills."""
        if getattr(fill, "symbol", None) != self.symbol:
            return
        side = getattr(fill, "side", None)
        quantity = getattr(fill, "quantity", None)
        if not isinstance(quantity, Decimal) or not quantity.is_finite() or quantity <= 0:
            return
        if side is Side.BUY:
            self._position_quantity += quantity
        elif side is Side.SELL:
            self._position_quantity = max(Decimal(0), self._position_quantity - quantity)
