from datetime import datetime, timezone
from decimal import Decimal

import pytest

from autotrader.strategy.ema_rsi_atr import (
    EmaRsiAtrSpotStrategy,
    calculate_indicators,
)


def flat_candles(count=80):
    rows = []
    for index in range(count):
        price = Decimal("100")
        rows.append([
            index * 300000,
            price,
            price + Decimal("1"),
            price - Decimal("1"),
            price,
            Decimal("10"),
        ])
    return rows


def test_indicator_calculation_requires_warmup_and_returns_finite_values():
    with pytest.raises(ValueError, match="52 closed"):
        calculate_indicators(flat_candles(51))
    result = calculate_indicators(flat_candles())
    assert result.ema_fast == Decimal("100")
    assert result.ema_slow == Decimal("100")
    assert result.rsi == Decimal("50")
    assert result.atr > 0
    assert not result.crossed_up
    assert not result.crossed_down


@pytest.mark.asyncio
async def test_strategy_does_not_open_a_position_without_a_crossover():
    strategy = EmaRsiAtrSpotStrategy()
    result = await strategy.propose({
        "symbol": "BTC/USDT",
        "candles": flat_candles(),
        "mark_price": Decimal("100"),
        "position_quantity": Decimal("0"),
        "equity": Decimal("1000"),
        "available_quote": Decimal("1000"),
    })
    assert result == ()


@pytest.mark.asyncio
async def test_strategy_only_closes_existing_long_on_bearish_cross():
    strategy = EmaRsiAtrSpotStrategy()
    candles = flat_candles()
    # Strong late decline creates a bearish fast/slow EMA crossover.
    for index in range(25):
        price = Decimal(100 - index * 2)
        candles.append([
            (80 + index) * 300000,
            price + Decimal("0.5"),
            price + Decimal("1"),
            price - Decimal("1"),
            price,
            Decimal("10"),
        ])
    result = await strategy.propose({
        "symbol": "BTC/USDT",
        "candles": candles,
        "mark_price": Decimal("50"),
        "position_quantity": Decimal("0.01"),
        "equity": Decimal("1000"),
        "available_quote": Decimal("1000"),
    })
    assert len(result) == 1
    assert result[0].side.value == "sell"
    assert result[0].proposed_quantity == Decimal("0.01")
    assert result[0].take_profit_price is None
