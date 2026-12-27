"""Chronological walk-forward windows with optional leakage embargoes."""
from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from autotrader.contracts import Bar


@dataclass(frozen=True, slots=True)
class WalkForwardFold:
    train: tuple[Bar, ...]
    validation: tuple[Bar, ...]
    test: tuple[Bar, ...]


def walk_forward_splits(
    bars: Sequence[Bar],
    *,
    train_size: int,
    validation_size: int,
    test_size: int,
    step_size: int,
    anchored: bool = False,
    embargo_size: int = 0,
) -> Iterator[WalkForwardFold]:
    """Yield chronological train/validation/test folds without random shuffling.

    embargo_size observations are excluded between train/validation and
    validation/test. This helps prevent adjacent-window leakage when labels or
    features have a forward-looking horizon. It does not replace purging
    overlapping labels or checking feature timestamps.

    With anchored=True, each training window starts at the first observation.
    Otherwise, training windows roll forward. No parameter tuning is performed.
    """
    sizes = {
        "train_size": train_size,
        "validation_size": validation_size,
        "test_size": test_size,
        "step_size": step_size,
    }
    for name, value in sizes.items():
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise ValueError(f"{name} must be a positive integer")
    if not isinstance(embargo_size, int) or isinstance(embargo_size, bool) or embargo_size < 0:
        raise ValueError("embargo_size must be a non-negative integer")
    if not isinstance(anchored, bool):
        raise TypeError("anchored must be a boolean")

    window_size = train_size + validation_size + test_size + 2 * embargo_size
    if len(bars) < window_size:
        raise ValueError("not enough observations for one train/validation/test fold")

    symbol = bars[0].symbol
    previous_timestamp = None
    for bar in bars:
        if bar.symbol != symbol:
            raise ValueError("walk-forward input must contain one symbol")
        if previous_timestamp is not None and bar.timestamp <= previous_timestamp:
            raise ValueError("bars must be strictly increasing by timestamp")
        previous_timestamp = bar.timestamp

    start = 0
    while start + window_size <= len(bars):
        train_start = 0 if anchored else start
        train_end = start + train_size
        validation_start = train_end + embargo_size
        validation_end = validation_start + validation_size
        test_start = validation_end + embargo_size
        test_end = test_start + test_size
        yield WalkForwardFold(
            train=tuple(bars[train_start:train_end]),
            validation=tuple(bars[validation_start:validation_end]),
            test=tuple(bars[test_start:test_end]),
        )
        start += step_size
