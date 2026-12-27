"""Mandatory fail-closed gate between untrusted proposals and execution."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from autotrader.engine.signals import ExecutionAuthorization, SignalProposal
from autotrader.order_constraints import check_order_constraints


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
    def from_portfolio_policy(cls, policy: Any) -> IndependentRiskGate:
        """Bind the concrete portfolio policy; missing/invalid snapshots reject."""
        def evaluate(proposal: SignalProposal, snapshot: Any) -> tuple[bool, Decimal, str]:
            from autotrader.risk_policy import AccountRiskSnapshot
            if isinstance(snapshot, Mapping):
                snapshot = AccountRiskSnapshot(**snapshot)
            if not isinstance(snapshot, AccountRiskSnapshot):
                raise TypeError("AccountRiskSnapshot is required")
            decision = policy.evaluate(proposal, snapshot)
            if not decision.allowed:
                return False, Decimal(0), decision.reason

            market = snapshot.market_metadata
            if market is None:
                return False, Decimal(0), "market metadata is missing; pre-trade checks fail closed"
            if market.get("symbol") != proposal.instrument_id:
                return False, Decimal(0), "market metadata symbol does not match the proposal instrument"
            if market.get("active") is not True:
                return False, Decimal(0), "market is inactive or its active status is unknown"

            market_type = market.get("type")
            is_derivative = (
                market.get("swap") is True
                or market.get("future") is True
                or market_type in {"swap", "future"}
            )
            is_spot = market.get("spot") is True or market_type == "spot"
            if not is_derivative and not is_spot:
                return False, Decimal(0), "market type is missing or unclassified"
            contract_multiplier = Decimal(1)
            if is_derivative:
                if proposal.leverage is None:
                    return False, Decimal(0), "derivative orders require an explicit leverage setting"
                if proposal.side.value == "sell" and not proposal.reduce_only:
                    return False, Decimal(0), "derivative sell orders must be explicitly reduce-only"
                if (
                    proposal.side.value == "sell"
                    and proposal.position_mode == "hedged"
                    and proposal.position_side != "LONG"
                ):
                    return False, Decimal(0), "hedged sell reductions must target the LONG position"
                if proposal.side.value == "buy" and proposal.reduce_only:
                    return False, Decimal(0), "buy reduce-only orders are not supported by the current long-only policy"
                if market.get("inverse") is True or market.get("linear") is not True:
                    return False, Decimal(0), (
                        "inverse or unclassified derivative contract requires a venue-specific notional model"
                    )
                raw_contract_size = market.get("contractSize")
                if isinstance(raw_contract_size, (bool, float)) or raw_contract_size is None:
                    return False, Decimal(0), "linear derivative contractSize is missing or not normalized"
                try:
                    contract_multiplier = (
                        raw_contract_size
                        if isinstance(raw_contract_size, Decimal)
                        else Decimal(str(raw_contract_size))
                    )
                except (InvalidOperation, TypeError, ValueError):
                    return False, Decimal(0), "linear derivative contractSize is invalid"
                if (
                    not contract_multiplier.is_finite()
                    or contract_multiplier <= 0
                    or contract_multiplier != snapshot.contract_multiplier
                ):
                    return False, Decimal(0), (
                        "risk snapshot contract multiplier does not match exchange market metadata"
                    )
            else:
                if snapshot.contract_multiplier != Decimal(1):
                    return False, Decimal(0), "Spot market must use a contract multiplier of one"
                if proposal.leverage is not None or proposal.reduce_only:
                    return False, Decimal(0), "Spot orders cannot specify leverage or reduce-only"

            order_price = proposal.limit_price or snapshot.mark_price
            constraints = check_order_constraints(
                market,
                amount=proposal.proposed_quantity,
                price=order_price,
                contract_multiplier=contract_multiplier,
            )
            if not constraints.accepted:
                return False, Decimal(0), (
                    "market order constraints rejected: " + ", ".join(constraints.violations)
                )
            return True, decision.approved_quantity, decision.reason + "; market constraints passed"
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
            raw_reference_price = (
                snapshot.get("mark_price")
                if isinstance(snapshot, Mapping)
                else getattr(snapshot, "mark_price", None)
            )
            reference_price = None
            if raw_reference_price is not None:
                if isinstance(raw_reference_price, (bool, float)):
                    return GateResult(False, None, "risk reference price is not Decimal-safe")
                try:
                    reference_price = (
                        raw_reference_price
                        if isinstance(raw_reference_price, Decimal)
                        else Decimal(str(raw_reference_price))
                    )
                except (InvalidOperation, TypeError, ValueError):
                    return GateResult(False, None, "risk reference price is invalid")
                if not reference_price.is_finite() or reference_price <= 0:
                    return GateResult(False, None, "risk reference price is invalid")
            authorization = ExecutionAuthorization.issue(
                proposal,
                quantity,
                self._policy_version,
                reference_price=reference_price,
            )
            return GateResult(True, authorization, reason or "approved")
        except Exception:  # noqa: BLE001 - safety boundary must fail closed on any evaluator error.
            return GateResult(False, None, "risk evaluation failed closed")
