from datetime import datetime, timezone
from decimal import Decimal

import pytest

from autotrader.contracts import Bar, OrderIntent, Side


def test_bar_rejects_non_finite_ohlcv():
    with pytest.raises(ValueError, match="finite"):
        Bar(
            symbol="TEST",
            timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
            open=Decimal("NaN"),
            high=Decimal("12"),
            low=Decimal("9"),
            close=Decimal("11"),
            volume=Decimal("100"),
        )


def test_order_intent_rejects_non_finite_quantity():
    with pytest.raises(ValueError, match="finite"):
        OrderIntent("TEST", Side.BUY, Decimal("Infinity"), "invalid quantity")
