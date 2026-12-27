"""Mandatory fail-closed gate between untrusted proposals and execution."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal

from autotrader.engine.signals import ExecutionAuthorization, SignalProposal


@dataclass(frozen=True, slots=True)
class GateResult:
    approved: bool
    authorization: ExecutionAuthorization | None
    reason: str


class IndependentRiskGate:
    """Policy is injected separately; model/strategy objects are never accepted here."""

    def __init__(self, evaluator: Callable[[SignalProposal, Mapping[str, object]], tuple[bool, Decimal, str]],
                 *, policy_version: str) -> None:
        if not policy_version.strip():
            raise ValueError("policy_version is required")
        self._evaluator = evaluator
        self._policy_version = policy_version
        self._halted = False

    def emergency_stop(self) -> None:
        self._halted = True

    def reset(self, *, operator_authorized: bool) -> None:
        if not operator_authorized:
            raise PermissionError("risk reset requires explicit operator authorization")
        self._halted = False

    def authorize(self, proposal: SignalProposal, snapshot: Mapping[str, object]) -> GateResult:
        if self._halted:
            return GateResult(False, None, "emergency stop is active")
        try:
            allowed, quantity, reason = self._evaluator(proposal, snapshot)
            if not allowed:
                return GateResult(False, None, reason or "risk policy rejected proposal")
            if not quantity.is_finite() or quantity <= 0 or quantity > proposal.proposed_quantity:
                return GateResult(False, None, "risk evaluator returned invalid quantity")
            authorization = ExecutionAuthorization.issue(
                proposal, quantity, self._policy_version
            )
            return GateResult(True, authorization, reason or "approved")
        except Exception:  # noqa: BLE001 - safety boundary must fail closed on any evaluator error.
            return GateResult(False, None, "risk evaluation failed closed")
