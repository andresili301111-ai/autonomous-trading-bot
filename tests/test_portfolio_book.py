from decimal import Decimal

import pytest

from autotrader.portfolio_book import (
    MarketKind, PortfolioBook, PositionSide, TrackedOrder,
)


def test_hedge_positions_and_multiple_orders_are_tracked_separately():
    book = PortfolioBook()
    book.add_order(TrackedOrder("buy-1", "x", "acct", "BTC/USDT:USDT",
                                MarketKind.SWAP, "buy", Decimal("2")))
    book.add_order(TrackedOrder("sell-1", "x", "acct", "BTC/USDT:USDT",
                                MarketKind.SWAP, "sell", Decimal("1")))
    book.apply_fill(venue="x", fill_id="f1", order_id="buy-1",
                    quantity=Decimal("2"), price=Decimal("100"))
    book.apply_fill(venue="x", fill_id="f2", order_id="sell-1",
                    quantity=Decimal("1"), price=Decimal("110"))
    assert len(book.snapshot()["positions"]) == 2
    assert {p.side for p in book.snapshot()["positions"]} == {
        PositionSide.LONG, PositionSide.SHORT
    }


def test_spot_sell_cannot_create_naked_short():
    book = PortfolioBook()
    book.add_order(TrackedOrder("sell", "x", "acct", "BTC/USDT",
                                MarketKind.SPOT, "sell", Decimal("1")))
    with pytest.raises(ValueError, match="inventory"):
        book.apply_fill(venue="x", fill_id="f", order_id="sell",
                        quantity=Decimal("1"), price=Decimal("100"))


def test_fill_idempotency_rejects_duplicate_fill():
    book = PortfolioBook()
    book.add_order(TrackedOrder("buy", "x", "acct", "BTC/USDT",
                                MarketKind.SPOT, "buy", Decimal("1")))
    args = dict(venue="x", fill_id="f", order_id="buy",
                quantity=Decimal("1"), price=Decimal("100"))
    book.apply_fill(**args)
    with pytest.raises(ValueError, match="duplicate"):
        book.apply_fill(**args)
