"""Deterministic intraday signal research and risk-plan construction.

This module emits proposals only. It never submits orders and is not connected
to the production BotController. All indicators use completed OHLCV bars.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from datetime import datetime
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from enum import Enum

from autotrader.contracts import Bar

ZERO = Decimal(0)
ONE = Decimal(1)
HUNDRED = Decimal(100)
MAX_RISK_PER_TRADE = Decimal("0.005")
MAX_DAILY_LOSS = Decimal("0.01")
MAX_DRAWDOWN = Decimal("0.05")
MAX_MARGIN_ALLOCATION = Decimal("0.25")
MAX_FUTURES_LEVERAGE = Decimal(2)
MAX_TRADES_PER_DAY = 4
MAX_OPEN_POSITIONS = 2
MAX_HOLDING_BARS = 12


class MarketType(str, Enum):
    SPOT = "spot"
    FUTURES = "futures"


class PositionSide(str, Enum):
    LONG = "long"
    SHORT = "short"


class StrategyId(str, Enum):
    TREND_PULLBACK = "trend_pullback"
    RANGE_REVERSION = "range_reversion"
    DONCHIAN_BREAKOUT = "donchian_breakout"
    VWAP_RECLAIM = "vwap_reclaim"


@dataclass(frozen=True, slots=True)
class IntradayParameters:
    """Research parameters for 15m entries and 1h regime confirmation."""

    atr_period: int = 14
    adx_period: int = 14
    trend_fast_period: int = 20
    trend_slow_period: int = 50
    range_period: int = 20
    breakout_period: int = 20
    vwap_period: int = 32
    minimum_volume_ratio: Decimal = Decimal("1.50")
    minimum_vwap_volume_ratio: Decimal = Decimal("1.20")
    minimum_trend_adx: Decimal = Decimal(20)
    minimum_breakout_adx: Decimal = Decimal(24)
    minimum_vwap_adx: Decimal = Decimal(18)
    maximum_range_adx: Decimal = Decimal(18)
    max_holding_bars: int = 12

    def __post_init__(self) -> None:
        for name in (
            "atr_period",
            "adx_period",
            "trend_fast_period",
            "trend_slow_period",
            "range_period",
            "breakout_period",
            "vwap_period",
            "max_holding_bars",
        ):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 2:
                raise ValueError(f"{name} must be an integer >= 2")
        if self.max_holding_bars > MAX_HOLDING_BARS:
            raise ValueError("max_holding_bars cannot exceed 12")
        if self.trend_fast_period >= self.trend_slow_period:
            raise ValueError("trend_fast_period must be smaller than trend_slow_period")
        for name in (
            "minimum_volume_ratio",
            "minimum_vwap_volume_ratio",
            "minimum_trend_adx",
            "minimum_breakout_adx",
            "minimum_vwap_adx",
            "maximum_range_adx",
        ):
            value = getattr(self, name)
            if not isinstance(value, Decimal) or not value.is_finite() or value <= ZERO:
                raise ValueError(f"{name} must be a finite positive Decimal")
        if self.maximum_range_adx >= self.minimum_trend_adx:
            raise ValueError("maximum_range_adx must be below minimum_trend_adx")
        if self.minimum_breakout_adx < self.minimum_trend_adx:
            raise ValueError("minimum_breakout_adx cannot be below minimum_trend_adx")


@dataclass(frozen=True, slots=True)
class SignalProposal:
    """A closed-bar signal. Reference prices are not guaranteed execution prices."""

    strategy_id: StrategyId
    symbol: str
    side: PositionSide
    signal_time: datetime
    reference_price: Decimal
    atr: Decimal
    stop_atr_multiple: Decimal
    reward_risk: Decimal
    max_holding_bars: int
    score: int
    rationale: str

    def __post_init__(self) -> None:
        if not self.symbol:
            raise ValueError("symbol must not be empty")
        if self.signal_time.tzinfo is None or self.signal_time.utcoffset() is None:
            raise ValueError("signal_time must be timezone-aware")
        for name in ("reference_price", "atr", "stop_atr_multiple", "reward_risk"):
            value = getattr(self, name)
            if not isinstance(value, Decimal) or not value.is_finite() or value <= ZERO:
                raise ValueError(f"{name} must be a finite positive Decimal")
        if not 1 <= self.score <= 100:
            raise ValueError("score must be between 1 and 100")
        if self.max_holding_bars < 1:
            raise ValueError("max_holding_bars must be positive")


@dataclass(frozen=True, slots=True)
class IntradayRiskPolicy:
    """Explicit limits. These must be configured by the account owner."""

    risk_fraction: Decimal
    max_daily_loss_fraction: Decimal
    max_drawdown_fraction: Decimal
    max_margin_allocation_fraction: Decimal
    max_leverage: Decimal
    max_trades_per_day: int
    max_open_positions: int
    max_holding_bars: int

    def __post_init__(self) -> None:
        for name in (
            "risk_fraction",
            "max_daily_loss_fraction",
            "max_drawdown_fraction",
            "max_margin_allocation_fraction",
        ):
            value = getattr(self, name)
            if (
                not isinstance(value, Decimal)
                or not value.is_finite()
                or not ZERO < value < ONE
            ):
                raise ValueError(f"{name} must be a finite fraction between 0 and 1")
        if self.risk_fraction > MAX_RISK_PER_TRADE:
            raise ValueError("risk_fraction cannot exceed 0.5% per trade")
        if self.max_daily_loss_fraction > MAX_DAILY_LOSS:
            raise ValueError("max_daily_loss_fraction cannot exceed 1%")
        if self.max_drawdown_fraction > MAX_DRAWDOWN:
            raise ValueError("max_drawdown_fraction cannot exceed 5%")
        if self.max_margin_allocation_fraction > MAX_MARGIN_ALLOCATION:
            raise ValueError("max_margin_allocation_fraction cannot exceed 25%")
        if (
            not isinstance(self.max_leverage, Decimal)
            or not self.max_leverage.is_finite()
            or self.max_leverage < ONE
            or self.max_leverage > MAX_FUTURES_LEVERAGE
        ):
            raise ValueError("max_leverage must be between 1x and 2x")
        for name in ("max_trades_per_day", "max_open_positions", "max_holding_bars"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if self.max_trades_per_day > MAX_TRADES_PER_DAY:
            raise ValueError("max_trades_per_day cannot exceed 4")
        if self.max_open_positions > MAX_OPEN_POSITIONS:
            raise ValueError("max_open_positions cannot exceed 2")
        if self.max_holding_bars > MAX_HOLDING_BARS:
            raise ValueError("max_holding_bars cannot exceed 12")


@dataclass(frozen=True, slots=True)
class TradePlan:
    strategy_id: StrategyId
    symbol: str
    market_type: MarketType
    side: PositionSide
    quantity: Decimal
    entry_reference: Decimal
    stop_loss: Decimal
    take_profit: Decimal
    notional: Decimal
    estimated_risk: Decimal
    risk_budget: Decimal
    max_holding_bars: int
    leverage_cap: Decimal


def _validate_bars(bars: Sequence[Bar], *, minimum: int, name: str) -> str:
    if len(bars) < minimum:
        raise ValueError(f"{name} requires at least {minimum} completed bars")
    symbol = bars[0].symbol
    previous: datetime | None = None
    for bar in bars:
        if bar.symbol != symbol:
            raise ValueError(f"{name} contains multiple symbols")
        if previous is not None and bar.timestamp <= previous:
            raise ValueError(f"{name} timestamps must be strictly increasing")
        previous = bar.timestamp
    return symbol


def _ema(values: Sequence[Decimal], period: int) -> list[Decimal | None]:
    if period < 1:
        raise ValueError("EMA period must be positive")
    result: list[Decimal | None] = [None] * len(values)
    if len(values) < period:
        return result
    current = sum(values[:period], ZERO) / Decimal(period)
    result[period - 1] = current
    alpha = Decimal(2) / Decimal(period + 1)
    for index in range(period, len(values)):
        current = alpha * values[index] + (ONE - alpha) * current
        result[index] = current
    return result


def _atr(bars: Sequence[Bar], period: int) -> Decimal:
    if len(bars) < period + 1:
        raise ValueError("not enough bars for ATR")
    true_ranges: list[Decimal] = []
    for index, bar in enumerate(bars):
        if index == 0:
            true_ranges.append(bar.high - bar.low)
            continue
        previous_close = bars[index - 1].close
        true_ranges.append(
            max(
                bar.high - bar.low,
                abs(bar.high - previous_close),
                abs(bar.low - previous_close),
            )
        )
    return sum(true_ranges[-period:], ZERO) / Decimal(period)


def _rsi(values: Sequence[Decimal], period: int = 14) -> Decimal:
    if len(values) < period + 1:
        raise ValueError("not enough values for RSI")
    gains = ZERO
    losses = ZERO
    for previous, current in zip(values[-period - 1 : -1], values[-period:]):
        change = current - previous
        if change > ZERO:
            gains += change
        elif change < ZERO:
            losses -= change
    average_gain = gains / Decimal(period)
    average_loss = losses / Decimal(period)
    if average_loss == ZERO:
        return HUNDRED if average_gain > ZERO else Decimal(50)
    relative_strength = average_gain / average_loss
    return HUNDRED - HUNDRED / (ONE + relative_strength)


def _floor_step(value: Decimal, step: Decimal) -> Decimal:
    return (value / step).to_integral_value(rounding=ROUND_FLOOR) * step


def _ceil_step(value: Decimal, step: Decimal) -> Decimal:
    return (value / step).to_integral_value(rounding=ROUND_CEILING) * step


def _mean(values: Sequence[Decimal]) -> Decimal:
    if not values:
        raise ValueError("mean requires values")
    return sum(values, ZERO) / Decimal(len(values))


def _population_std(values: Sequence[Decimal]) -> Decimal:
    mean = _mean(values)
    variance = _mean([(value - mean) ** 2 for value in values])
    return variance.sqrt()


def _volume_ratio(bars: Sequence[Bar], period: int = 20) -> Decimal:
    if len(bars) < period + 1:
        raise ValueError("not enough bars for volume ratio")
    baseline = _mean([bar.volume for bar in bars[-period - 1 : -1]])
    if baseline <= ZERO:
        return ZERO
    return bars[-1].volume / baseline


def _adx(
    bars: Sequence[Bar], period: int
) -> tuple[Decimal, Decimal, Decimal] | None:
    """Return Wilder ADX, +DI and -DI for the latest completed bar."""
    if len(bars) < period * 2 + 1:
        return None
    true_ranges: list[Decimal] = []
    positive_dm: list[Decimal] = []
    negative_dm: list[Decimal] = []
    for previous, current in pairwise(bars):
        up_move = current.high - previous.high
        down_move = previous.low - current.low
        positive_dm.append(up_move if up_move > down_move and up_move > ZERO else ZERO)
        negative_dm.append(down_move if down_move > up_move and down_move > ZERO else ZERO)
        true_ranges.append(
            max(
                current.high - current.low,
                abs(current.high - previous.close),
                abs(current.low - previous.close),
            )
        )

    smoothed_tr = sum(true_ranges[:period], ZERO)
    smoothed_plus = sum(positive_dm[:period], ZERO)
    smoothed_minus = sum(negative_dm[:period], ZERO)

    def directional_values() -> tuple[Decimal, Decimal, Decimal]:
        if smoothed_tr <= ZERO:
            return ZERO, ZERO, ZERO
        plus_di = Decimal(100) * smoothed_plus / smoothed_tr
        minus_di = Decimal(100) * smoothed_minus / smoothed_tr
        denominator = plus_di + minus_di
        dx = (
            Decimal(100) * abs(plus_di - minus_di) / denominator
            if denominator > ZERO
            else ZERO
        )
        return plus_di, minus_di, dx

    plus_di, minus_di, first_dx = directional_values()
    dx_values = [first_dx]
    for index in range(period, len(true_ranges)):
        smoothed_tr = smoothed_tr - smoothed_tr / Decimal(period) + true_ranges[index]
        smoothed_plus = smoothed_plus - smoothed_plus / Decimal(period) + positive_dm[index]
        smoothed_minus = smoothed_minus - smoothed_minus / Decimal(period) + negative_dm[index]
        plus_di, minus_di, dx = directional_values()
        dx_values.append(dx)
    if len(dx_values) < period:
        return None
    adx = _mean(dx_values[:period])
    for dx in dx_values[period:]:
        adx = (adx * Decimal(period - 1) + dx) / Decimal(period)
    return adx, plus_di, minus_di


def _higher_timeframe_bias(
    bars: Sequence[Bar], fast_period: int, slow_period: int
) -> PositionSide | None:
    closes = [bar.close for bar in bars]
    fast = _ema(closes, fast_period)
    slow = _ema(closes, slow_period)
    if fast[-1] is None or slow[-1] is None or fast[-4] is None:
        return None
    if fast[-1] > slow[-1] and fast[-1] > fast[-4]:
        return PositionSide.LONG
    if fast[-1] < slow[-1] and fast[-1] < fast[-4]:
        return PositionSide.SHORT
    return None


def _make_signal(
    *,
    strategy_id: StrategyId,
    bar: Bar,
    side: PositionSide,
    atr: Decimal,
    stop_multiple: str,
    reward_risk: str,
    max_holding_bars: int,
    score: int,
    rationale: str,
) -> SignalProposal:
    return SignalProposal(
        strategy_id=strategy_id,
        symbol=bar.symbol,
        side=side,
        signal_time=bar.timestamp,
        reference_price=bar.close,
        atr=atr,
        stop_atr_multiple=Decimal(stop_multiple),
        reward_risk=Decimal(reward_risk),
        max_holding_bars=max_holding_bars,
        score=score,
        rationale=rationale,
    )


class IntradayStrategySuite:
    """Four independent 15m strategies with 1h regime confirmation."""

    def __init__(self, parameters: IntradayParameters | None = None) -> None:
        self.parameters = parameters or IntradayParameters()

    def evaluate(
        self,
        bars_15m: Sequence[Bar],
        bars_1h: Sequence[Bar],
        market_type: MarketType,
    ) -> tuple[SignalProposal, ...]:
        symbol = _validate_bars(
            bars_15m,
            minimum=max(
                self.parameters.trend_slow_period + 4,
                self.parameters.breakout_period + 1,
                self.parameters.vwap_period + 1,
                self.parameters.atr_period + 1,
                self.parameters.range_period + 1,
                self.parameters.adx_period * 2 + 1,
            ),
            name="15m data",
        )
        higher_symbol = _validate_bars(
            bars_1h,
            minimum=max(
                self.parameters.trend_slow_period + 4,
                self.parameters.adx_period * 2 + 1,
            ),
            name="1h data",
        )
        if symbol != higher_symbol:
            raise ValueError("15m and 1h data must refer to the same symbol")
        if not isinstance(market_type, MarketType):
            raise TypeError("market_type must be MarketType")

        signals = (
            self._trend_pullback(bars_15m, bars_1h),
            self._range_reversion(bars_15m, bars_1h),
            self._donchian_breakout(bars_15m, bars_1h),
            self._vwap_reclaim(bars_15m, bars_1h),
        )
        available = [signal for signal in signals if signal is not None]
        if market_type is MarketType.SPOT:
            available = [signal for signal in available if signal.side is PositionSide.LONG]
        return tuple(sorted(available, key=lambda signal: signal.score, reverse=True))

    def select_one(
        self,
        bars_15m: Sequence[Bar],
        bars_1h: Sequence[Bar],
        market_type: MarketType,
    ) -> SignalProposal | None:
        signals = self.evaluate(bars_15m, bars_1h, market_type)
        if not signals:
            return None
        directions = {signal.side for signal in signals}
        if len(directions) != 1:
            return None
        return signals[0]

    def _trend_pullback(
        self, bars: Sequence[Bar], higher: Sequence[Bar]
    ) -> SignalProposal | None:
        p = self.parameters
        bias = _higher_timeframe_bias(higher, p.trend_fast_period, p.trend_slow_period)
        higher_strength = _adx(higher, p.adx_period)
        if (
            bias is None
            or higher_strength is None
            or higher_strength[0] < p.minimum_trend_adx
        ):
            return None
        if (
            bias is PositionSide.LONG and higher_strength[1] <= higher_strength[2]
        ) or (
            bias is PositionSide.SHORT and higher_strength[2] <= higher_strength[1]
        ):
            return None
        closes = [bar.close for bar in bars]
        fast = _ema(closes, p.trend_fast_period)
        slow = _ema(closes, p.trend_slow_period)
        if fast[-1] is None or slow[-1] is None:
            return None
        current_rsi = _rsi(closes)
        previous_rsi = _rsi(closes[:-1])
        bar = bars[-1]
        atr = _atr(bars, p.atr_period)
        if bias is PositionSide.LONG:
            pullback = bar.low <= fast[-1] * Decimal("1.005") and bar.close >= fast[-1]
            momentum = Decimal(45) <= current_rsi <= Decimal(62) and current_rsi > previous_rsi
            aligned = bar.close > slow[-1]
        else:
            pullback = bar.high >= fast[-1] * Decimal("0.995") and bar.close <= fast[-1]
            momentum = Decimal(38) <= current_rsi <= Decimal(55) and current_rsi < previous_rsi
            aligned = bar.close < slow[-1]
        if not (pullback and momentum and aligned):
            return None
        return _make_signal(
            strategy_id=StrategyId.TREND_PULLBACK,
            bar=bar,
            side=bias,
            atr=atr,
            stop_multiple="1.5",
            reward_risk="1.8",
            max_holding_bars=min(12, p.max_holding_bars),
            score=82,
            rationale="1h EMA/ADX regime + directional DI + 15m EMA pullback + RSI recovery",
        )

    def _range_reversion(
        self, bars: Sequence[Bar], higher: Sequence[Bar]
    ) -> SignalProposal | None:
        p = self.parameters
        closes = [bar.close for bar in bars]
        sample = closes[-p.range_period :]
        deviation = _population_std(sample)
        if deviation == ZERO:
            return None
        mean = _mean(sample)
        z_score = (closes[-1] - mean) / deviation
        rsi = _rsi(closes)
        htf_fast = _ema([bar.close for bar in higher], p.trend_fast_period)[-1]
        htf_slow = _ema([bar.close for bar in higher], p.trend_slow_period)[-1]
        if htf_fast is None or htf_slow is None:
            return None
        higher_strength = _adx(higher, p.adx_period)
        if higher_strength is None or higher_strength[0] > p.maximum_range_adx:
            return None
        spread = abs(htf_fast - htf_slow) / higher[-1].close
        if spread > Decimal("0.003"):
            return None
        bar = bars[-1]
        atr = _atr(bars, p.atr_period)
        if z_score <= Decimal("-2.0") and rsi <= Decimal(32):
            side = PositionSide.LONG
            rationale = "range regime + lower Bollinger deviation + oversold RSI"
        elif z_score >= Decimal("2.0") and rsi >= Decimal(68):
            side = PositionSide.SHORT
            rationale = "range regime + upper Bollinger deviation + overbought RSI"
        else:
            return None
        return _make_signal(
            strategy_id=StrategyId.RANGE_REVERSION,
            bar=bar,
            side=side,
            atr=atr,
            stop_multiple="1.25",
            reward_risk="1.3",
            max_holding_bars=min(8, p.max_holding_bars),
            score=74,
            rationale=rationale,
        )

    def _donchian_breakout(
        self, bars: Sequence[Bar], higher: Sequence[Bar]
    ) -> SignalProposal | None:
        p = self.parameters
        bias = _higher_timeframe_bias(higher, p.trend_fast_period, p.trend_slow_period)
        higher_strength = _adx(higher, p.adx_period)
        if (
            bias is None
            or higher_strength is None
            or higher_strength[0] < p.minimum_breakout_adx
        ):
            return None
        if (
            bias is PositionSide.LONG and higher_strength[1] <= higher_strength[2]
        ) or (
            bias is PositionSide.SHORT and higher_strength[2] <= higher_strength[1]
        ):
            return None
        previous = bars[-p.breakout_period - 1 : -1]
        bar = bars[-1]
        atr = _atr(bars, p.atr_period)
        volume_ratio = _volume_ratio(bars)
        if volume_ratio < p.minimum_volume_ratio:
            return None
        if bias is PositionSide.LONG:
            boundary = max(item.high for item in previous)
            broken = bar.close > boundary + atr * Decimal("0.10")
        else:
            boundary = min(item.low for item in previous)
            broken = bar.close < boundary - atr * Decimal("0.10")
        if not broken:
            return None
        return _make_signal(
            strategy_id=StrategyId.DONCHIAN_BREAKOUT,
            bar=bar,
            side=bias,
            atr=atr,
            stop_multiple="1.7",
            reward_risk="2.0",
            max_holding_bars=min(12, p.max_holding_bars),
            score=88,
            rationale="1h ADX/DI trend regime + 15m Donchian breakout + 1.5x relative volume",
        )

    def _vwap_reclaim(
        self, bars: Sequence[Bar], higher: Sequence[Bar]
    ) -> SignalProposal | None:
        p = self.parameters
        bias = _higher_timeframe_bias(higher, p.trend_fast_period, p.trend_slow_period)
        higher_strength = _adx(higher, p.adx_period)
        if (
            bias is None
            or higher_strength is None
            or higher_strength[0] < p.minimum_vwap_adx
        ):
            return None
        if (
            bias is PositionSide.LONG and higher_strength[1] <= higher_strength[2]
        ) or (
            bias is PositionSide.SHORT and higher_strength[2] <= higher_strength[1]
        ):
            return None
        if _volume_ratio(bars) < p.minimum_vwap_volume_ratio:
            return None
        window = bars[-p.vwap_period :]
        total_volume = sum((bar.volume for bar in window), ZERO)
        if total_volume <= ZERO:
            return None
        vwap = sum(
            (((bar.high + bar.low + bar.close) / Decimal(3)) * bar.volume for bar in window),
            ZERO,
        ) / total_volume
        previous_window = bars[-p.vwap_period - 1 : -1]
        previous_volume = sum((bar.volume for bar in previous_window), ZERO)
        if previous_volume <= ZERO:
            return None
        previous_vwap = sum(
            (((bar.high + bar.low + bar.close) / Decimal(3)) * bar.volume for bar in previous_window),
            ZERO,
        ) / previous_volume
        bar = bars[-1]
        previous_close = bars[-2].close
        if bias is PositionSide.LONG:
            reclaimed = previous_close <= previous_vwap and bar.close > vwap
        else:
            reclaimed = previous_close >= previous_vwap and bar.close < vwap
        if not reclaimed:
            return None
        rsi = _rsi([item.close for item in bars])
        if bias is PositionSide.LONG and not Decimal(48) <= rsi <= Decimal(66):
            return None
        if bias is PositionSide.SHORT and not Decimal(34) <= rsi <= Decimal(52):
            return None
        return _make_signal(
            strategy_id=StrategyId.VWAP_RECLAIM,
            bar=bar,
            side=bias,
            atr=_atr(bars, p.atr_period),
            stop_multiple="1.4",
            reward_risk="1.5",
            max_holding_bars=min(10, p.max_holding_bars),
            score=78,
            rationale="1h ADX/DI trend regime + 15m VWAP reclaim + volume and RSI confirmation",
        )


def build_trade_plan(
    signal: SignalProposal,
    *,
    entry_price: Decimal,
    equity: Decimal,
    market_type: MarketType,
    policy: IntradayRiskPolicy,
    contract_multiplier: Decimal = ONE,
    fee_rate: Decimal,
    slippage_rate: Decimal,
    lot_step: Decimal,
    tick_size: Decimal,
    current_daily_loss_fraction: Decimal = ZERO,
    current_drawdown_fraction: Decimal = ZERO,
    trades_today: int = 0,
    open_positions: int = 0,
) -> TradePlan:
    """Size a proposal against explicit risk, venue cost, exposure and session limits.

    The caller must pass the actual/expected entry price available at execution.
    Stop execution is not guaranteed; gaps and venue failures can exceed budget.
    """
    if not isinstance(signal, SignalProposal):
        raise TypeError("signal must be SignalProposal")
    if not isinstance(policy, IntradayRiskPolicy):
        raise TypeError("policy must be IntradayRiskPolicy")
    if not isinstance(market_type, MarketType):
        raise TypeError("market_type must be MarketType")
    for name, value in (
        ("entry_price", entry_price),
        ("equity", equity),
        ("contract_multiplier", contract_multiplier),
        ("lot_step", lot_step),
        ("tick_size", tick_size),
    ):
        if not isinstance(value, Decimal) or not value.is_finite() or value <= ZERO:
            raise ValueError(f"{name} must be a finite positive Decimal")
    for name, value in (("fee_rate", fee_rate), ("slippage_rate", slippage_rate)):
        if not isinstance(value, Decimal) or not value.is_finite() or not ZERO <= value < ONE:
            raise ValueError(f"{name} must be a finite Decimal in [0, 1)")
    for name, value in (
        ("current_daily_loss_fraction", current_daily_loss_fraction),
        ("current_drawdown_fraction", current_drawdown_fraction),
    ):
        if not isinstance(value, Decimal) or not value.is_finite() or value < ZERO:
            raise ValueError(f"{name} must be a finite non-negative Decimal")
    if not isinstance(trades_today, int) or isinstance(trades_today, bool) or trades_today < 0:
        raise ValueError("trades_today must be a non-negative integer")
    if not isinstance(open_positions, int) or isinstance(open_positions, bool) or open_positions < 0:
        raise ValueError("open_positions must be a non-negative integer")
    if market_type is MarketType.SPOT and signal.side is PositionSide.SHORT:
        raise ValueError("spot strategy cannot open short exposure")
    if current_daily_loss_fraction >= policy.max_daily_loss_fraction:
        raise ValueError("daily loss limit reached; new entries are blocked")
    if current_drawdown_fraction >= policy.max_drawdown_fraction:
        raise ValueError("maximum drawdown limit reached; new entries are blocked")
    if trades_today >= policy.max_trades_per_day:
        raise ValueError("maximum trades per day reached")
    if open_positions >= policy.max_open_positions:
        raise ValueError("maximum open positions reached")
    if market_type is MarketType.SPOT and policy.max_leverage != ONE:
        raise ValueError("spot risk policy must use 1x leverage")

    stop_distance = signal.atr * signal.stop_atr_multiple
    if signal.side is PositionSide.LONG:
        stop_loss = _floor_step(entry_price - stop_distance, tick_size)
        if stop_loss <= ZERO or stop_loss >= entry_price:
            raise ValueError("computed long stop failed tick validation")
        effective_stop_distance = entry_price - stop_loss
        take_profit = _ceil_step(
            entry_price + effective_stop_distance * signal.reward_risk, tick_size
        )
        if take_profit <= entry_price:
            raise ValueError("computed long target failed tick validation")
    else:
        stop_loss = _ceil_step(entry_price + stop_distance, tick_size)
        if stop_loss <= entry_price:
            raise ValueError("computed short stop failed tick validation")
        effective_stop_distance = stop_loss - entry_price
        take_profit = _floor_step(
            entry_price - effective_stop_distance * signal.reward_risk, tick_size
        )
        if take_profit <= ZERO or take_profit >= entry_price:
            raise ValueError("computed short target failed tick validation")

    # Round-trip fees and adverse slippage are budgeted once per unit.
    estimated_cost_per_unit = (
        entry_price * contract_multiplier * (Decimal(2) * fee_rate + Decimal(2) * slippage_rate)
    )
    risk_per_unit = effective_stop_distance * contract_multiplier + estimated_cost_per_unit
    remaining_daily_loss = policy.max_daily_loss_fraction - current_daily_loss_fraction
    remaining_drawdown = policy.max_drawdown_fraction - current_drawdown_fraction
    effective_risk_fraction = min(
        policy.risk_fraction, remaining_daily_loss, remaining_drawdown
    )
    if effective_risk_fraction <= ZERO:
        raise ValueError("remaining daily-loss or drawdown budget is exhausted")
    risk_budget = equity * effective_risk_fraction
    raw_quantity = risk_budget / risk_per_unit
    effective_leverage = ONE if market_type is MarketType.SPOT else policy.max_leverage
    allowed_notional = equity * policy.max_margin_allocation_fraction * effective_leverage
    quantity_by_notional = allowed_notional / (entry_price * contract_multiplier)
    raw_quantity = min(raw_quantity, quantity_by_notional)
    quantity = (raw_quantity / lot_step).to_integral_value(rounding=ROUND_FLOOR) * lot_step
    if quantity <= ZERO:
        raise ValueError("risk budget is below the venue minimum quantity step")
    notional = quantity * entry_price * contract_multiplier
    estimated_risk = quantity * risk_per_unit
    if estimated_risk > risk_budget:
        raise ValueError("rounded position exceeds the configured risk budget")
    return TradePlan(
        strategy_id=signal.strategy_id,
        symbol=signal.symbol,
        market_type=market_type,
        side=signal.side,
        quantity=quantity,
        entry_reference=entry_price,
        stop_loss=stop_loss,
        take_profit=take_profit,
        notional=notional,
        estimated_risk=estimated_risk,
        risk_budget=risk_budget,
        max_holding_bars=min(signal.max_holding_bars, policy.max_holding_bars),
        leverage_cap=policy.max_leverage,
    )
