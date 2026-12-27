from decimal import Decimal

import pytest

from autotrader.portfolio_book import (
    MarketKind, PortfolioBook, PositionSide, TrackedOrder,
)


def _order(
    order_id: str, side: str, quantity: str, *,
    market_kind: MarketKind = MarketKind.SWAP,
    position_side: PositionSide = PositionSide.LONG,
    reduce_only: bool = False,
    account_id: str = "acct",
) -> TrackedOrder:
    return TrackedOrder(
        order_id, "x", account_id, "BTC/USDT:USDT", market_kind, side,
        Decimal(quantity), position_side=(
            position_side if market_kind is not MarketKind.SPOT else None
        ), reduce_only=reduce_only,
    )


def _fill(
    book: PortfolioBook, order_id: str, fill_id: str, side_quantity: str,
    price: str, *, account_id: str = "acct",
) -> None:
    book.apply_fill(
        venue="x", account_id=account_id, fill_id=fill_id, order_id=order_id,
        quantity=Decimal(side_quantity), price=Decimal(price),
    )


def test_hedge_positions_and_multiple_orders_are_tracked_separately():
    book = PortfolioBook()
    book.add_order(_order("buy-1", "buy", "2"))
    book.add_order(_order("sell-1", "sell", "1", position_side=PositionSide.SHORT))
    _fill(book, "buy-1", "f1", "2", "100")
    _fill(book, "sell-1", "f2", "1", "110")
    assert len(book.snapshot()["positions"]) == 2
    assert {p.side for p in book.snapshot()["positions"]} == {
        PositionSide.LONG, PositionSide.SHORT
    }


def test_derivative_long_can_be_partially_and_fully_closed_then_reversed():
    book = PortfolioBook()
    book.add_order(_order("open-long", "buy", "3"))
    _fill(book, "open-long", "f1", "3", "100")

    book.add_order(_order("partial-close", "sell", "1", reduce_only=True))
    _fill(book, "partial-close", "f2", "1", "110")
    long_position = next(p for p in book.snapshot()["positions"] if p.side is PositionSide.LONG)
    assert long_position.quantity == Decimal("2")
    assert long_position.realized_pnl == Decimal("10")

    book.add_order(_order("close-long", "sell", "2", reduce_only=True))
    _fill(book, "close-long", "f3", "2", "90")
    assert not [p for p in book.snapshot()["positions"] if p.side is PositionSide.LONG]

    # Reversal is explicit: close the old hedge leg, then open the opposite leg.
    book.add_order(_order(
        "open-short", "sell", "1", position_side=PositionSide.SHORT
    ))
    _fill(book, "open-short", "f4", "1", "95")
    short_position = next(
        p for p in book.snapshot()["positions"] if p.side is PositionSide.SHORT
    )
    assert short_position.quantity == Decimal("1")


def test_reduce_only_rejects_opening_and_overclosing():
    book = PortfolioBook()
    book.add_order(_order("bad-open", "buy", "1", reduce_only=True))
    with pytest.raises(ValueError, match="opening side"):
        _fill(book, "bad-open", "f1", "1", "100")

    book.add_order(_order("open", "buy", "1"))
    _fill(book, "open", "f2", "1", "100")
    book.add_order(_order("overclose", "sell", "2", reduce_only=True))
    with pytest.raises(ValueError, match="exceeds existing position"):
        _fill(book, "overclose", "f3", "2", "100")


def test_spot_sell_cannot_create_naked_short():
    book = PortfolioBook()
    book.add_order(_order(
        "sell", "sell", "1", market_kind=MarketKind.SPOT
    ))
    with pytest.raises(ValueError, match="inventory"):
        _fill(book, "sell", "f", "1", "100")


def test_fill_and_order_identity_are_scoped_to_account_and_venue():
    book = PortfolioBook()
    book.add_order(_order("same-id", "buy", "1", account_id="account-a"))
    book.add_order(_order("same-id", "buy", "1", account_id="account-b"))
    _fill(book, "same-id", "same-fill", "1", "100", account_id="account-a")
    _fill(book, "same-id", "same-fill", "1", "100", account_id="account-b")
    assert len(book.snapshot()["positions"]) == 2


def test_invalid_order_side_decimal_and_market_kind_are_rejected():
    with pytest.raises(ValueError, match="side"):
        TrackedOrder(
            "bad", "x", "acct", "BTC/USDT", MarketKind.SPOT, "hold", Decimal("1")
        )
    with pytest.raises(ValueError, match="finite Decimal"):
        TrackedOrder(
            "bad", "x", "acct", "BTC/USDT", MarketKind.SPOT, "buy", Decimal("NaN")
        )
    with pytest.raises(ValueError, match="position_side"):
        TrackedOrder(
            "bad", "x", "acct", "BTC/USDT:USDT", MarketKind.SWAP,
            "buy", Decimal("1")
        )


def test_fill_idempotency_rejects_duplicate_fill():
    book = PortfolioBook()
    book.add_order(_order("buy", "buy", "1", market_kind=MarketKind.SPOT))
    _fill(book, "buy", "f", "1", "100")
    with pytest.raises(ValueError, match="duplicate"):
        _fill(book, "buy", "f", "1", "100")
