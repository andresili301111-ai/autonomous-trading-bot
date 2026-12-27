"""Canonical exchange adapter contracts; implementations remain venue-specific."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Protocol, runtime_checkable

from autotrader.engine.signals import AccountMode, ExecutionAuthorization


@runtime_checkable
class ExchangeAdapter(Protocol):
    exchange_id: str
    account_mode: AccountMode

    async def fetch_markets(self) -> Sequence[Mapping[str, object]]: ...
    async def fetch_balances(self) -> Mapping[str, Decimal]: ...
    async def fetch_positions(self) -> Sequence[Mapping[str, object]]: ...
    async def fetch_open_orders(self) -> Sequence[Mapping[str, object]]: ...
    async def submit_order(self, authorization: ExecutionAuthorization) -> str: ...
    async def cancel_order(self, venue_order_id: str, instrument_id: str) -> None: ...

