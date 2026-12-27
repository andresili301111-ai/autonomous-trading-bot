"""Deterministic entry protections inspired by Freqtrade.

Protections only block new entries. They never authorize exits, change position
size, or submit orders. Callers must persist closed-trade records and supply
the relevant history on each evaluation.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

ZERO = Decimal(0)
_STOPLOSS_REASONS = frozenset({"stop_loss", "stoploss", "trailing_stop_loss"})


def _duration(name: str, value: timedelta) -> None:
    if not isinstance(value, timedelta) or value < timedelta(0):
        raise ValueError(f"{name} must be a non-negative timedelta")


@dataclass(frozen=True, slots=True)
class ClosedTradeRecord:
    """Minimal immutable trade outcome needed by entry protections."""
    pair: str
    closed_at: datetime
    profit_ratio: Decimal
    exit_reason: str

    def __post_init__(self) -> None:
        if not isinstance(self.pair, str) or not self.pair.strip():
            raise ValueError("pair must be a non-empty string")
        if not isinstance(self.closed_at, datetime) or self.closed_at.tzinfo is None or self.closed_at.utcoffset() is None:
            raise ValueError("closed_at must be timezone-aware")
        if not isinstance(self.profit_ratio, Decimal) or not self.profit_ratio.is_finite():
            raise ValueError("profit_ratio must be a finite Decimal")
        if not isinstance(self.exit_reason, str) or not self.exit_reason.strip():
            raise ValueError("exit_reason must be a non-empty string")


@dataclass(frozen=True, slots=True)
class ProtectionConfig:
    """Explicit operator-owned entry lock rules; zero durations disable a rule."""
    cooldown_period: timedelta = timedelta(0)
    stoploss_lookback: timedelta = timedelta(days=1)
    stoploss_trade_limit: int = 3
    stoploss_cooldown: timedelta = timedelta(hours=1)
    stoploss_global: bool = False
    low_profit_lookback: timedelta = timedelta(days=7)
    low_profit_min_trades: int = 4
    low_profit_min_average: Decimal = Decimal("0")
    low_profit_cooldown: timedelta = timedelta(days=1)

    def __post_init__(self) -> None:
        for name in ("cooldown_period", "stoploss_lookback", "stoploss_cooldown", "low_profit_lookback", "low_profit_cooldown"):
            _duration(name, getattr(self, name))
        for name in ("stoploss_trade_limit", "low_profit_min_trades"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if not isinstance(self.stoploss_global, bool):
            raise TypeError("stoploss_global must be a boolean")
        if not isinstance(self.low_profit_min_average, Decimal) or not self.low_profit_min_average.is_finite():
            raise ValueError("low_profit_min_average must be a finite Decimal")


@dataclass(frozen=True, slots=True)
class ProtectionDecision:
    allowed: bool
    locked_until: datetime | None
    reasons: tuple[str, ...]


class ProtectionManager:
    """Evaluate entry locks from closed trades using event time, not wall time."""

    def __init__(self, config: ProtectionConfig | None = None) -> None:
        if config is not None and not isinstance(config, ProtectionConfig):
            raise TypeError("config must be a ProtectionConfig")
        self.config = config if config is not None else ProtectionConfig()

    def evaluate_entry(self, pair: str, *, now: datetime,
                       closed_trades: Sequence[ClosedTradeRecord]) -> ProtectionDecision:
        if not isinstance(pair, str) or not pair.strip():
            raise ValueError("pair must be a non-empty string")
        if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("now must be timezone-aware")
        if not isinstance(closed_trades, Sequence):
            raise TypeError("closed_trades must be a sequence")
        if any(not isinstance(trade, ClosedTradeRecord) for trade in closed_trades):
            raise TypeError("closed_trades must contain ClosedTradeRecord values")

        cfg = self.config
        reasons: list[str] = []
        lock_until: datetime | None = None

        def add_lock_until(reason: str, expiry: datetime) -> None:
            nonlocal lock_until
            if expiry <= now:
                return
            lock_until = expiry if lock_until is None else max(lock_until, expiry)
            reasons.append(reason)

        pair_history = [trade for trade in closed_trades if trade.pair == pair and trade.closed_at <= now]

        if cfg.cooldown_period > timedelta(0) and pair_history:
            latest = max(trade.closed_at for trade in pair_history)
            if latest + cfg.cooldown_period > now:
                candidate = latest + cfg.cooldown_period
                lock_until = candidate if lock_until is None else max(lock_until, candidate)
                reasons.append("cooldown period after the most recent closed trade")

        if cfg.stoploss_cooldown > timedelta(0):
            cutoff = now - cfg.stoploss_lookback
            stoploss_history = [
                trade for trade in closed_trades
                if trade.closed_at <= now and trade.closed_at >= cutoff
                and (cfg.stoploss_global or trade.pair == pair)
                and trade.exit_reason.strip().lower().replace("-", "_") in _STOPLOSS_REASONS
            ]
            if len(stoploss_history) >= cfg.stoploss_trade_limit:
                latest_stoploss = max(trade.closed_at for trade in stoploss_history)
                add_lock_until(
                    f"stoploss guard: {len(stoploss_history)} stop-loss exits in lookback",
                    latest_stoploss + cfg.stoploss_cooldown,
                )

        if cfg.low_profit_cooldown > timedelta(0):
            cutoff = now - cfg.low_profit_lookback
            low_profit_history = [trade for trade in pair_history if trade.closed_at >= cutoff]
            if len(low_profit_history) >= cfg.low_profit_min_trades:
                average = sum((trade.profit_ratio for trade in low_profit_history), ZERO) / Decimal(len(low_profit_history))
                if average < cfg.low_profit_min_average:
                    latest_close = max(trade.closed_at for trade in low_profit_history)
                    add_lock_until(
                        f"low-profit pair: average return {average} is below {cfg.low_profit_min_average}",
                        latest_close + cfg.low_profit_cooldown,
                    )

        return ProtectionDecision(not reasons, lock_until, tuple(reasons))
