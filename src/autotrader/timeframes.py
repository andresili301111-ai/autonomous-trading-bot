"""Deterministic UTC OHLCV aggregation for fixed-length intraday/day timeframes.

Only complete, closed buckets are emitted by default. This prevents a strategy
from mistaking a partial or still-forming higher-timeframe candle for a closed
candle. Source timestamps follow the CCXT convention: candle opening time.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import datetime, timezone
from decimal import Decimal

from autotrader.contracts import Bar

_TIMEFRAME_PATTERN = re.compile(r"([1-9][0-9]*)([smhd])")
_UNIT_SECONDS = {"s": 1, "m": 60, "h": 3_600, "d": 86_400}


def timeframe_seconds(timeframe: str) -> int:
    """Convert a fixed UTC timeframe (for example 5m, 1h or 1d) to seconds."""
    if not isinstance(timeframe, str):
        raise TypeError("timeframe must be a string")
    match = _TIMEFRAME_PATTERN.fullmatch(timeframe)
    if match is None:
        raise ValueError("timeframe must be a positive fixed interval in s, m, h or d")
    return int(match.group(1)) * _UNIT_SECONDS[match.group(2)]


def aggregate_ohlcv(
    bars: Sequence[Bar],
    *,
    source_timeframe: str,
    target_timeframe: str,
    include_partial: bool = False,
    as_of: datetime | None = None,
) -> tuple[Bar, ...]:
    """Aggregate ordered source bars into aligned target bars.

    Input timestamps are source-candle opening times and must be UTC-epoch
    aligned to the source interval, strictly increasing, unique, and for a
    single instrument. Missing source bars cause the containing target bucket
    to be omitted unless include_partial is enabled. By default, the target
    bucket must also have ended by as_of (UTC now when omitted), so a full
    count of source bars cannot accidentally expose a still-forming candle.
    include_partial=True explicitly opts into incomplete/current buckets.
    """
    if not isinstance(include_partial, bool):
        raise TypeError("include_partial must be a boolean")
    current = as_of or datetime.now(timezone.utc)
    if not isinstance(current, datetime) or current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("as_of must be a timezone-aware datetime")
    as_of_epoch = current.astimezone(timezone.utc).timestamp()
    source_seconds = timeframe_seconds(source_timeframe)
    target_seconds = timeframe_seconds(target_timeframe)
    if target_seconds < source_seconds or target_seconds % source_seconds:
        raise ValueError("target timeframe must be an integer multiple of source timeframe")
    if not bars:
        return ()

    symbol: str | None = None
    previous_epoch: int | None = None
    buckets: dict[int, list[Bar]] = {}
    for bar in bars:
        if not isinstance(bar, Bar):
            raise TypeError("bars must contain Bar instances")
        if symbol is None:
            symbol = bar.symbol
        elif bar.symbol != symbol:
            raise ValueError("all bars must belong to the same instrument")

        timestamp = bar.timestamp.astimezone(timezone.utc)
        if timestamp.microsecond:
            raise ValueError("bar timestamps must have whole-second precision")
        epoch = int(timestamp.timestamp())
        if epoch % source_seconds:
            raise ValueError("bar timestamp is not aligned to the source timeframe")
        if previous_epoch is not None and epoch <= previous_epoch:
            raise ValueError("bar timestamps must be strictly increasing and unique")
        previous_epoch = epoch

        bucket_start = epoch - (epoch % target_seconds)
        buckets.setdefault(bucket_start, []).append(bar)

    expected_count = target_seconds // source_seconds
    aggregated: list[Bar] = []
    for bucket_start, members in sorted(buckets.items()):
        complete = len(members) == expected_count and all(
            int(member.timestamp.timestamp()) == bucket_start + index * source_seconds
            for index, member in enumerate(members)
        )
        bucket_closed = bucket_start + target_seconds <= as_of_epoch
        if not include_partial and (not complete or not bucket_closed):
            continue
        aggregated.append(Bar(
            symbol=symbol or "",
            timestamp=datetime.fromtimestamp(bucket_start, tz=timezone.utc),
            open=members[0].open,
            high=max(member.high for member in members),
            low=min(member.low for member in members),
            close=members[-1].close,
            volume=sum((member.volume for member in members), start=Decimal(0)),
        ))
    return tuple(aggregated)
