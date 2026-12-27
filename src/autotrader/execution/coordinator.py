"""Authorization-only execution coordinator with idempotency protection."""
from __future__ import annotations

from datetime import datetime, timezone

from autotrader.engine.signals import AccountMode, ExecutionAuthorization
from autotrader.engine.ports import DemoExecutionPort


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
        return await self._adapter.submit(authorization)

