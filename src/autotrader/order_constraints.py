"""Read-only validation of proposed order values against CCXT market limits.

This module does not submit orders. It checks only constraints present in the
public market metadata and reports missing constraints separately.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any


def _positive_decimal(value: Any, field: str) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, bool) or isinstance(value, float):
        raise ValueError(f"{field} must be a Decimal, integer, or decimal string")
    try:
        result = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise ValueError(f"{field} is not a valid decimal value") from error
    if not result.is_finite() or result <= 0:
        raise ValueError(f"{field} must be finite and greater than zero")
    return result


@dataclass(frozen=True, slots=True)
class MarketOrderConstraints:
    """Known amount and quote-cost bounds for one CCXT market."""

    active: bool | None
    min_amount: Decimal | None
    max_amount: Decimal | None
    min_cost: Decimal | None
    max_cost: Decimal | None

    @classmethod
    def from_ccxt_market(cls, market: Mapping[str, Any]) -> "MarketOrderConstraints":
        if not isinstance(market, Mapping):
            raise TypeError("market must be a mapping")
        limits = market.get("limits") or {}
        if not isinstance(limits, Mapping):
            raise ValueError("market.limits must be a mapping")
        amount = limits.get("amount") or {}
        cost = limits.get("cost") or {}
        if not isinstance(amount, Mapping) or not isinstance(cost, Mapping):
            raise ValueError("amount and cost limits must be mappings")
        active = market.get("active")
        if active is not None and not isinstance(active, bool):
            raise ValueError("market.active must be a boolean when supplied")
        return cls(
            active=active,
            min_amount=_positive_decimal(amount.get("min"), "limits.amount.min"),
            max_amount=_positive_decimal(amount.get("max"), "limits.amount.max"),
            min_cost=_positive_decimal(cost.get("min"), "limits.cost.min"),
            max_cost=_positive_decimal(cost.get("max"), "limits.cost.max"),
        )


@dataclass(frozen=True, slots=True)
class OrderConstraintResult:
    """Validation outcome; unknown metadata is never silently treated as valid."""

    accepted: bool
    violations: tuple[str, ...]
    unknown_constraints: tuple[str, ...]
    estimated_cost: Decimal


def check_order_constraints(
    market: Mapping[str, Any],
    *,
    amount: Decimal,
    price: Decimal,
    require_known_minima: bool = True,
) -> OrderConstraintResult:
    """Check a proposed amount/price against known CCXT amount and cost bounds.

    The caller must pass Decimal values. Cost is estimated as amount * price;
    contract-specific notional rules require venue-specific validation and are
    intentionally not guessed here.
    """
    if not isinstance(amount, Decimal) or not amount.is_finite() or amount <= 0:
        raise ValueError("amount must be a finite positive Decimal")
    if not isinstance(price, Decimal) or not price.is_finite() or price <= 0:
        raise ValueError("price must be a finite positive Decimal")
    if not isinstance(require_known_minima, bool):
        raise TypeError("require_known_minima must be a boolean")

    constraints = MarketOrderConstraints.from_ccxt_market(market)
    cost = amount * price
    violations: list[str] = []
    unknown: list[str] = []

    if constraints.active is False:
        violations.append("market_inactive")
    if constraints.min_amount is None:
        unknown.append("min_amount")
        if require_known_minima:
            violations.append("min_amount_unknown")
    elif amount < constraints.min_amount:
        violations.append("amount_below_minimum")
    if constraints.max_amount is not None and amount > constraints.max_amount:
        violations.append("amount_above_maximum")

    if constraints.min_cost is None:
        unknown.append("min_cost")
        if require_known_minima:
            violations.append("min_cost_unknown")
    elif cost < constraints.min_cost:
        violations.append("cost_below_minimum")
    if constraints.max_cost is not None and cost > constraints.max_cost:
        violations.append("cost_above_maximum")

    if constraints.active is None:
        unknown.append("market_active_status")

    return OrderConstraintResult(
        accepted=not violations,
        violations=tuple(violations),
        unknown_constraints=tuple(unknown),
        estimated_cost=cost,
    )
