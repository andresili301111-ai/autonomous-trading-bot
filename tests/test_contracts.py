from datetime import datetime, timezone
from decimal import Decimal

import pytest

from autotrader.contracts import Bar, OrderIntent, Side


def make_bar(**overrides):
    values = {
        "symbol": "TEST",
        "timestamp": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "open": Decimal("10"),
        "high": Decimal("12"),
        "low": Decimal("9"),
        "close": Decimal("11"),
        "volume": Decimal("100"),
    }
    values.update(overrides)
    return Bar(**values)


def test_bar_accepts_valid_timezone_aware_ohlcv():
    assert make_bar().symbol == "TEST"


def test_bar_rejects_naive_timestamp():
    with pytest.raises(ValueError, match="timezone-aware"):
        make_bar(timestamp=datetime(2026, 1, 1))


def test_bar_rejects_inconsistent_high():
    with pytest.raises(ValueError, match="high"):
        make_bar(high=Decimal("10.5"))


def test_order_intent_is_only_a_proposal():
    intent = OrderIntent("TEST", Side.BUY, Decimal("1"), "test signal")
    assert intent.side is Side.BUY
    assert intent.quantity == Decimal("1")


def test_order_intent_rejects_non_positive_quantity():
    with pytest.raises(ValueError, match="positive"):
        OrderIntent("TEST", Side.BUY, Decimal("0"), "invalid")
