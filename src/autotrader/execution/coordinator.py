"""Authorization-only execution coordinator with idempotency protection."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
from uuid import UUID

from autotrader.engine.ports import DemoExecutionPort
from autotrader.engine.signals import AccountMode, ExecutionAuthorization


class ExecutionCoordinator:
    def __init__(self, adapter: DemoExecutionPort) -> None:
        if adapter.account_mode is not AccountMode.DEMO:
            raise ValueError("only Demo execution adapters are accepted")
        self._adapter = adapter
        self._consumed: set[str] = set()
        # Reserve a proposal before awaiting the venue. Keep the reservation
        # after errors/timeouts because the venue may have accepted the order.
        self._submitted_proposals: set[str] = set()

    async def submit(self, authorization: ExecutionAuthorization) -> str:
        if authorization.account_mode is not AccountMode.DEMO:
            raise ValueError("authorization is not Demo-scoped")
        now = datetime.now(timezone.utc)
        if now < authorization.issued_at or now >= authorization.expires_at:
            raise ValueError("execution authorization is expired or not yet valid")
        key = str(authorization.authorization_id)
        proposal_key = str(authorization.proposal_id)
        if key in self._consumed:
            raise ValueError("authorization has already been consumed")
        if proposal_key in self._submitted_proposals:
            raise ValueError("proposal has already been submitted or has an unknown outcome")
        self._consumed.add(key)
        self._submitted_proposals.add(proposal_key)
        venue_order_id = await self._adapter.submit(authorization)
        if not isinstance(venue_order_id, str) or not venue_order_id.strip():
            raise RuntimeError("Demo adapter returned no venue order id; reconcile before retrying")
        return venue_order_id

    async def cancel_order(self, venue_order_id: str, instrument_id: str) -> object:
        if not venue_order_id or not instrument_id:
            raise ValueError("venue_order_id and instrument_id are required")
        cancel = getattr(self._adapter, "cancel_order", None)
        if not callable(cancel):
            raise NotImplementedError("Demo adapter does not implement order cancellation")
        return await cancel(venue_order_id, instrument_id)

    async def cancel_trigger_order(self, venue_order_id: str, instrument_id: str) -> object:
        if not venue_order_id or not instrument_id:
            raise ValueError("venue_order_id and instrument_id are required")
        cancel = getattr(self._adapter, "cancel_trigger_order", None)
        if not callable(cancel):
            raise NotImplementedError("Demo adapter does not implement trigger-order cancellation")
        return await cancel(venue_order_id, instrument_id)

    async def fetch_order(self, venue_order_id: str, instrument_id: str) -> object:
        if not venue_order_id or not instrument_id:
            raise ValueError("venue_order_id and instrument_id are required")
        fetch = getattr(self._adapter, "fetch_order", None)
        if not callable(fetch):
            raise NotImplementedError("Demo adapter does not implement order status queries")
        return await fetch(venue_order_id, instrument_id)

    async def reconcile(self) -> Mapping[str, object]:
        reconcile = getattr(self._adapter, "reconcile", None)
        if not callable(reconcile):
            raise NotImplementedError("Demo adapter does not implement reconciliation")
        result = await reconcile()
        if not isinstance(result, Mapping):
            raise TypeError("Demo reconciliation must return a mapping")
        return result



    async def fetch_my_trades(
        self,
        instrument_id: str | None,
        *,
        since: int | None = None,
        limit: int = 100,
    ) -> tuple[Mapping[str, object], ...]:
        fetch = getattr(self._adapter, "fetch_my_trades", None)
        if not callable(fetch):
            raise NotImplementedError("Demo adapter does not implement fill history")
        return await fetch(instrument_id, since=since, limit=limit)

    async def fetch_order_trades(
        self, venue_order_id: str, instrument_id: str, *, limit: int = 1000
    ) -> tuple[Mapping[str, object], ...]:
        fetch = getattr(self._adapter, "fetch_order_trades", None)
        if not callable(fetch):
            raise NotImplementedError("Demo adapter does not implement order-scoped fill history")
        return await fetch(venue_order_id, instrument_id, limit=limit)


    def protection_for_order(self, venue_order_id: str):
        """Return the exact attached protection values prepared by the Demo adapter."""
        getter = getattr(self._adapter, "protection_for_order", None)
        if not callable(getter):
            return None
        return getter(venue_order_id)

    def release_definitive_rejection(self, proposal_id: UUID) -> None:
        """Release idempotency reservation only when no venue order was accepted."""
        self._submitted_proposals.discard(str(proposal_id))
