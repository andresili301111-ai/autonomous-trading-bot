from decimal import Decimal

import pytest

from autotrader.strategy.ema_rsi_atr import (
    EmaRsiAtrSpotStrategy,
    calculate_indicators,
)


def flat_candles(count=80):
    rows = []
    for index in range(count):
        price = Decimal(100)
        rows.append([
            index * 300000,
            price,
            price + Decimal(1),
            price - Decimal(1),
            price,
            Decimal(10),
        ])
    return rows


def test_indicator_calculation_requires_warmup_and_returns_finite_values():
    with pytest.raises(ValueError, match="52 closed"):
        calculate_indicators(flat_candles(51))
    result = calculate_indicators(flat_candles())
    assert result.ema_fast == Decimal(100)
    assert result.ema_slow == Decimal(100)
    assert result.rsi == Decimal(50)
    assert result.atr > 0
    assert not result.crossed_up
    assert not result.crossed_down


@pytest.mark.asyncio
async def test_strategy_does_not_open_a_position_without_a_crossover():
    strategy = EmaRsiAtrSpotStrategy()
    result = await strategy.propose({
        "symbol": "BTC/USDT",
        "candles": flat_candles(),
        "mark_price": Decimal(100),
        "position_quantity": Decimal(0),
        "equity": Decimal(1000),
        "available_quote": Decimal(1000),
    })
    assert result == ()


@pytest.mark.asyncio
async def test_strategy_only_closes_existing_long_on_bearish_cross():
    strategy = EmaRsiAtrSpotStrategy()
    candles = flat_candles()
    # One sharp final candle moves EMA20 below EMA50 on this bar.
    candles.append([
        80 * 300000,
        Decimal("50.5"),
        Decimal(51),
        Decimal(49),
        Decimal(50),
        Decimal(10),
    ])
    result = await strategy.propose({
        "symbol": "BTC/USDT",
        "candles": candles,
        "mark_price": Decimal(50),
        "position_quantity": Decimal("0.01"),
        "equity": Decimal(1000),
        "available_quote": Decimal(1000),
    })
    assert len(result) == 1
    assert result[0].side.value == "sell"
    assert result[0].proposed_quantity == Decimal("0.01")
    assert result[0].take_profit_price is None



@pytest.mark.asyncio
async def test_bullish_cross_creates_protected_ioc_limit_entry():
    strategy = EmaRsiAtrSpotStrategy()
    steps = [
        "-0.1", "0.1", "0.2", "-0.1", "0.2", "0.2", "-0.1", "-0.1",
        "-0.1", "0.2", "-0.05", "-0.05", "0.2", "0.2", "-0.1", "0.2",
        "0.1", "-0.05", "-0.05", "-0.1", "-0.1", "0.1", "-0.1", "0.2",
        "-0.05", "0.2", "-0.1", "-0.1", "-0.1", "-0.05", "-0.05", "0.2",
        "-0.05", "-0.1", "-0.05", "-0.1", "-0.1", "0.2", "-0.05", "0.2",
        "0.1", "0.2", "-0.05", "0.2", "0.2", "-0.05",
    ]
    closes = [Decimal(100) - Decimal(index) * Decimal("0.2") for index in range(15)]
    for step in steps:
        closes.append(closes[-1] + Decimal(step))
    candles = [
        [
            index * 300000,
            close,
            close + Decimal(1),
            close - Decimal(1),
            close,
            Decimal(10),
        ]
        for index, close in enumerate(closes)
    ]
    result = await strategy.propose({
        "symbol": "BTC/USDT",
        "candles": candles,
        "mark_price": Decimal(100),
        "ask": Decimal("100.1"),
        "position_quantity": Decimal(0),
        "equity": Decimal(1000),
        "available_quote": Decimal(1000),
    })
    assert len(result) == 1
    proposal = result[0]
    assert proposal.side.value == "buy"
    assert proposal.order_type == "limit"
    assert proposal.time_in_force == "IOC"
    assert proposal.limit_price == Decimal("100.1")
    assert proposal.stop_loss_price is not None
    assert proposal.take_profit_price is not None
    assert proposal.take_profit_price > proposal.limit_price
    assert proposal.proposed_quantity * proposal.limit_price <= Decimal("10")
