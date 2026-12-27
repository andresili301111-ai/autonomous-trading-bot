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

    async def submit(self, authorization: ExecutionAuthorization) -> str:
        if authorization.account_mode is not AccountMode.DEMO:
            raise ValueError("authorization is not Demo-scoped")
        now = datetime.now(timezone.utc)
        if now < authorization.issued_at or now >= authorization.expires_at:
            raise ValueError("execution authorization is expired or not yet valid")
        key = str(authorization.authorization_id)
        if key in self._consumed:
            raise ValueError("authorization has already been consumed")
        self._consumed.add(key)
        return await self._adapter.submit(authorization)

