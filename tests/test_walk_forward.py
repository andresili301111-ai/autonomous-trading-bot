from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from autotrader.contracts import Bar
from autotrader.walk_forward import walk_forward_splits


def bars(count):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return [
        Bar(
            symbol="TEST",
            timestamp=start + timedelta(days=index),
            open=Decimal(10),
            high=Decimal(11),
            low=Decimal(9),
            close=Decimal(10),
            volume=Decimal(100),
        )
        for index in range(count)
    ]


def test_rolling_walk_forward_splits_train_validation_and_test_chronologically():
    data = bars(12)
    folds = list(walk_forward_splits(
        data,
        train_size=4,
        validation_size=2,
        test_size=2,
        step_size=2,
    ))
    assert len(folds) == 3
    assert folds[0].train[-1].timestamp < folds[0].validation[0].timestamp
    assert folds[0].validation[-1].timestamp < folds[0].test[0].timestamp
    assert folds[1].train[0].timestamp == data[2].timestamp


def test_anchored_walk_forward_expands_training_window():
    data = bars(12)
    folds = list(walk_forward_splits(
        data,
        train_size=4,
        validation_size=2,
        test_size=2,
        step_size=2,
        anchored=True,
    ))
    assert folds[1].train[0].timestamp == data[0].timestamp
    assert len(folds[1].train) == 6


def test_walk_forward_rejects_unsorted_data():
    values = bars(8)
    with pytest.raises(ValueError, match="strictly increasing"):
        list(walk_forward_splits(
            [values[1], values[0], *values[2:]],
            train_size=2,
            validation_size=1,
            test_size=1,
            step_size=1,
        ))
