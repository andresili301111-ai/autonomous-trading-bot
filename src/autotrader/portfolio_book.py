"""Deterministic in-memory order/position book for event ingestion and tests.

Durable recovery must be backed by the SQLAlchemy store and venue reconciliation;
this class intentionally does not claim persistence or execute orders.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Mapping


class MarketKind(str, Enum):
    SPOT = "spot"
    FUTURE = "future"
    SWAP = "swap"


class PositionSide(str, Enum):
    LONG = "long"
    SHORT = "short"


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

    def __post_init__(self) -> None:
        if not self.order_id or not self.venue or not self.instrument:
            raise ValueError("order identity fields are required")
        if self.quantity <= 0 or self.filled < 0 or self.filled > self.quantity:
            raise ValueError("invalid order quantity or filled quantity")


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
    """Tracks concurrent orders and hedge-mode positions by full identity."""

    def __init__(self) -> None:
        self.orders: dict[str, TrackedOrder] = {}
        self.positions: dict[tuple[str, str, str, MarketKind, PositionSide], Position] = {}
        self._fill_ids: set[tuple[str, str]] = set()

    def add_order(self, order: TrackedOrder) -> None:
        if order.order_id in self.orders:
            raise ValueError("duplicate order id")
        self.orders[order.order_id] = order

    def apply_fill(self, *, venue: str, fill_id: str, order_id: str,
                   quantity: Decimal, price: Decimal) -> Position:
        if not fill_id or quantity <= 0 or price <= 0:
            raise ValueError("fill id, positive quantity and price are required")
        fill_key = (venue, fill_id)
        if fill_key in self._fill_ids:
            raise ValueError("duplicate fill")
        order = self.orders.get(order_id)
        if order is None or order.venue != venue:
            raise ValueError("unknown order or venue mismatch")
        if order.status not in {"open", "partially_filled"}:
            raise ValueError("order is not fillable")
        if order.filled + quantity > order.quantity:
            raise ValueError("fill exceeds remaining order quantity")
        if order.market_kind is MarketKind.SPOT and order.side.lower() == "sell":
            key = (venue, order.account_id, order.instrument, order.market_kind, PositionSide.LONG)
            current = self.positions.get(key)
            if current is None or current.quantity < quantity:
                raise ValueError("spot sell exceeds available long inventory")
            self._reduce(current, quantity, price)
            position = current
        else:
            side = PositionSide.LONG if order.side.lower() == "buy" else PositionSide.SHORT
            key = (venue, order.account_id, order.instrument, order.market_kind, side)
            position = self.positions.setdefault(key, Position(
                venue, order.account_id, order.instrument, order.market_kind, side
            ))
            self._increase(position, quantity, price)
        order.filled += quantity
        order.status = "filled" if order.filled == order.quantity else "partially_filled"
        self._fill_ids.add(fill_key)
        return position

    @staticmethod
    def _increase(position: Position, quantity: Decimal, price: Decimal) -> None:
        total = position.quantity + quantity
        position.average_entry = (
            (position.average_entry * position.quantity + price * quantity) / total
        )
        position.quantity = total

    @staticmethod
    def _reduce(position: Position, quantity: Decimal, price: Decimal) -> None:
        position.realized_pnl += (price - position.average_entry) * quantity
        position.quantity -= quantity
        if position.quantity == 0:
            position.average_entry = Decimal(0)

    def snapshot(self) -> Mapping[str, object]:
        return {
            "open_orders": tuple(order for order in self.orders.values()
                                 if order.status in {"open", "partially_filled"}),
            "positions": tuple(position for position in self.positions.values()
                               if position.quantity > 0),
        }
