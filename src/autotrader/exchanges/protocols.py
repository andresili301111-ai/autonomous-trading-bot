"""Read-only venue data contracts and separately authorized execution contract."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Protocol, runtime_checkable

from autotrader.engine.signals import AccountMode, ExecutionAuthorization


@runtime_checkable
class ReadOnlyExchangeAdapter(Protocol):
    """Public market and private account reads; never implies order authority."""

    exchange_id: str
    account_mode: AccountMode
    market_type: str

    async def fetch_markets(self) -> Sequence[Mapping[str, object]]: ...
    async def fetch_balances(self) -> Mapping[str, Decimal]: ...
    async def fetch_positions(self) -> Sequence[Mapping[str, object]]: ...
    async def fetch_open_orders(self) -> Sequence[Mapping[str, object]]: ...


@runtime_checkable
class ExchangeAdapter(ReadOnlyExchangeAdapter, Protocol):
    """Execution-capable Demo adapter requiring risk-issued authorization."""

    async def submit_order(self, authorization: ExecutionAuthorization) -> str: ...
    async def cancel_order(self, venue_order_id: str, instrument_id: str) -> None: ...
