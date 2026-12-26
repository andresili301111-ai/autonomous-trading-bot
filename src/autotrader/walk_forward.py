"""Chronological walk-forward window generation without random shuffling."""
from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from autotrader.contracts import Bar


@dataclass(frozen=True, slots=True)
class WalkForwardFold:
    train: tuple[Bar, ...]
    test: tuple[Bar, ...]


def walk_forward_splits(
    bars: Sequence[Bar],
    *,
    train_size: int,
    test_size: int,
    step_size: int,
    anchored: bool = False,
) -> Iterator[WalkForwardFold]:
    """Yield chronological train/test folds.

    With anchored=True, each training window starts at the first observation.
    Otherwise, training windows roll forward. No shuffling or parameter tuning
    is performed by this utility.
    """
    if train_size < 1 or test_size < 1 or step_size < 1:
        raise ValueError("train_size, test_size, and step_size must be positive")
    if len(bars) < train_size + test_size:
        raise ValueError("not enough observations for one train/test fold")

    symbol = bars[0].symbol
    previous_timestamp = None
    for bar in bars:
        if bar.symbol != symbol:
            raise ValueError("walk-forward input must contain one symbol")
        if previous_timestamp is not None and bar.timestamp <= previous_timestamp:
            raise ValueError("bars must be strictly increasing by timestamp")
        previous_timestamp = bar.timestamp

    start = 0
    while start + train_size + test_size <= len(bars):
        train_start = 0 if anchored else start
        train_end = start + train_size
        test_end = train_end + test_size
        yield WalkForwardFold(
            train=tuple(bars[train_start:train_end]),
            test=tuple(bars[train_end:test_end]),
        )
        start += step_size
