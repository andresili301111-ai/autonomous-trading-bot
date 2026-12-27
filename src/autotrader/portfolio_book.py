"""Deterministic in-memory order/position book for event ingestion and tests.

Derivative positions use explicit hedge-side semantics. A reversal is represented
as a close of the old leg followed by an open of the opposite leg; oversized closes
are rejected rather than silently flipping exposure. Durable recovery still
requires persistence and venue reconciliation.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum


class MarketKind(str, Enum):
    SPOT = "spot"
    FUTURE = "future"
    SWAP = "swap"


class PositionSide(str, Enum):
    LONG = "long"
    SHORT = "short"


def _valid_decimal(value: Decimal, field_name: str, *, allow_zero: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError(f"{field_name} must be a finite Decimal")
    if value < 0 or (value == 0 and not allow_zero):
        qualifier = "non-negative" if allow_zero else "positive"
        raise ValueError(f"{field_name} must be {qualifier}")


@dataclass(slots=True)
class TrackedOrder:
    order_id: str
    venue: str
    account_id: str
    instrument: str
    market_kind: MarketKind
    side: str
    quantity: Decimal
    filled: Decimal = Decimal(0)
    status: str = "open"
    position_side: PositionSide | None = None
    reduce_only: bool = False

    def __post_init__(self) -> None:
        if not all(isinstance(value, str) and value.strip() for value in (
            self.order_id, self.venue, self.account_id, self.instrument
        )):
            raise ValueError("order identity fields, including account_id, are required")
        if not isinstance(self.market_kind, MarketKind):
            raise TypeError("market_kind must be a MarketKind")
        if self.side not in {"buy", "sell"}:
            raise ValueError("side must be 'buy' or 'sell'")
        if self.position_side is not None and not isinstance(self.position_side, PositionSide):
            raise ValueError("position_side must be a PositionSide")
        if not isinstance(self.reduce_only, bool):
            raise TypeError("reduce_only must be a bool")
        _valid_decimal(self.quantity, "quantity")
        _valid_decimal(self.filled, "filled", allow_zero=True)
        if self.filled > self.quantity:
            raise ValueError("filled quantity cannot exceed order quantity")
        if self.status not in {"open", "partially_filled", "filled", "cancelled", "rejected"}:
            raise ValueError("invalid order status")
        if self.market_kind is MarketKind.SPOT:
            if self.position_side is not None or self.reduce_only:
                raise ValueError("Spot orders do not support position_side or reduce_only")
        elif self.position_side is None:
            raise ValueError("derivative orders require explicit position_side")


@dataclass(slots=True)
class Position:
    venue: str
    account_id: str
    instrument: str
    market_kind: MarketKind
    side: PositionSide
    quantity: Decimal = Decimal(0)
    average_entry: Decimal = Decimal(0)
    realized_pnl: Decimal = Decimal(0)


class PortfolioBook:
    """Tracks orders and hedge-mode positions by venue, account and instrument."""

    def __init__(self) -> None:
        self.orders: dict[tuple[str, str, str], TrackedOrder] = {}
        self.positions: dict[
            tuple[str, str, str, MarketKind, PositionSide], Position
        ] = {}
        self._fill_ids: set[tuple[str, str, str]] = set()

    def add_order(self, order: TrackedOrder) -> None:
        key = (order.venue, order.account_id, order.order_id)
        if key in self.orders:
            raise ValueError("duplicate order id for venue/account")
        self.orders[key] = order

    def apply_fill(
        self, *, venue: str, account_id: str, fill_id: str, order_id: str,
        quantity: Decimal, price: Decimal,
    ) -> Position:
        if not all(isinstance(value, str) and value.strip() for value in (
            venue, account_id, fill_id, order_id
        )):
            raise ValueError("venue, account_id, fill_id and order_id are required")
        _valid_decimal(quantity, "fill quantity")
        _valid_decimal(price, "fill price")
        fill_key = (venue, account_id, fill_id)
        if fill_key in self._fill_ids:
            raise ValueError("duplicate fill")
        order = self.orders.get((venue, account_id, order_id))
        if order is None:
            raise ValueError("unknown order or venue/account mismatch")
        if order.status not in {"open", "partially_filled"}:
            raise ValueError("order is not fillable")
        if order.filled + quantity > order.quantity:
            raise ValueError("fill exceeds remaining order quantity")

        position_side = (
            PositionSide.LONG if order.market_kind is MarketKind.SPOT
            else order.position_side
        )
        assert position_side is not None
        key = (venue, account_id, order.instrument, order.market_kind, position_side)
        position = self.positions.get(key)

        if order.market_kind is MarketKind.SPOT:
            if order.side == "sell":
                if position is None or position.quantity < quantity:
                    raise ValueError("spot sell exceeds available long inventory")
                self._reduce(position, quantity, price)
            else:
                position = self._get_or_create_position(key, order)
                self._increase(position, quantity, price)
        else:
            is_opening_side = (
                (position_side is PositionSide.LONG and order.side == "buy")
                or (position_side is PositionSide.SHORT and order.side == "sell")
            )
            if order.reduce_only and is_opening_side:
                raise ValueError("reduce_only order has opening side")
            if is_opening_side:
                position = self._get_or_create_position(key, order)
                self._increase(position, quantity, price)
            else:
                if position is None or position.quantity < quantity:
                    raise ValueError("derivative close exceeds existing position")
                self._reduce(position, quantity, price)

        order.filled += quantity
        order.status = "filled" if order.filled == order.quantity else "partially_filled"
        self._fill_ids.add(fill_key)
        return position

    def _get_or_create_position(
        self, key: tuple[str, str, str, MarketKind, PositionSide], order: TrackedOrder
    ) -> Position:
        return self.positions.setdefault(key, Position(
            order.venue, order.account_id, order.instrument,
            order.market_kind, key[-1],
        ))

    @staticmethod
    def _increase(position: Position, quantity: Decimal, price: Decimal) -> None:
        total = position.quantity + quantity
        position.average_entry = (
            (position.average_entry * position.quantity + price * quantity) / total
        )
        position.quantity = total

    @staticmethod
    def _reduce(position: Position, quantity: Decimal, price: Decimal) -> None:
        direction = Decimal(1) if position.side is PositionSide.LONG else Decimal(-1)
        position.realized_pnl += (price - position.average_entry) * quantity * direction
        position.quantity -= quantity
        if position.quantity == 0:
            position.average_entry = Decimal(0)

    def snapshot(self) -> Mapping[str, object]:
        return {
            "open_orders": tuple(
                order for order in self.orders.values()
                if order.status in {"open", "partially_filled"}
            ),
            "positions": tuple(
                position for position in self.positions.values() if position.quantity > 0
            ),
        }
