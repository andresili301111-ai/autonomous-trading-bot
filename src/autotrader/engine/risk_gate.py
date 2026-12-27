"""Mandatory fail-closed gate between untrusted proposals and execution."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from autotrader.engine.signals import ExecutionAuthorization, SignalProposal


@dataclass(frozen=True, slots=True)
class GateResult:
    approved: bool
    authorization: ExecutionAuthorization | None
    reason: str


class IndependentRiskGate:
    """A fail-closed gate. Production wiring should use from_portfolio_policy."""

    def __init__(self, evaluator: Callable[[SignalProposal, Any], tuple[bool, Decimal, str]],
                 *, policy_version: str) -> None:
        if not policy_version.strip():
            raise ValueError("policy_version is required")
        self._evaluator = evaluator
        self._policy_version = policy_version
        self._halted = False

    @classmethod
    def from_portfolio_policy(cls, policy: Any) -> "IndependentRiskGate":
        """Bind the concrete portfolio policy; missing/invalid snapshots reject."""
        def evaluate(proposal: SignalProposal, snapshot: Any) -> tuple[bool, Decimal, str]:
            from autotrader.risk_policy import AccountRiskSnapshot
            if isinstance(snapshot, Mapping):
                snapshot = AccountRiskSnapshot(**snapshot)
            if not isinstance(snapshot, AccountRiskSnapshot):
                raise TypeError("AccountRiskSnapshot is required")
            decision = policy.evaluate(proposal, snapshot)
            return decision.allowed, decision.approved_quantity, decision.reason
        return cls(evaluate, policy_version=policy.version)

    def emergency_stop(self) -> None:
        self._halted = True

    def reset(self, *, operator_authorized: bool) -> None:
        if not operator_authorized:
            raise PermissionError("risk reset requires explicit operator authorization")
        self._halted = False

    def authorize(self, proposal: SignalProposal, snapshot: Any) -> GateResult:
        if self._halted:
            return GateResult(False, None, "emergency stop is active")
        try:
            allowed, quantity, reason = self._evaluator(proposal, snapshot)
            if not allowed:
                return GateResult(False, None, reason or "risk policy rejected proposal")
            if not isinstance(quantity, Decimal) or not quantity.is_finite() or quantity <= 0 or quantity > proposal.proposed_quantity:
                return GateResult(False, None, "risk evaluator returned invalid quantity")
            authorization = ExecutionAuthorization.issue(proposal, quantity, self._policy_version)
            return GateResult(True, authorization, reason or "approved")
        except Exception:  # noqa: BLE001 - safety boundary must fail closed on any evaluator error.
            return GateResult(False, None, "risk evaluation failed closed")
