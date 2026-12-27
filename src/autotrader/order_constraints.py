"""Read-only validation of proposed order values against CCXT market limits.

This module does not submit orders. It checks the public amount, price and
quote-cost bounds, using contract-aware notional for linear derivatives.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any


def _positive_decimal(value: Any, field: str) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, (bool, float)):
        raise TypeError(f"{field} must be a Decimal, integer, or decimal string")
    try:
        result = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise ValueError(f"{field} is not a valid decimal value") from error
    if not result.is_finite() or result <= 0:
        raise ValueError(f"{field} must be finite and greater than zero")
    return result


@dataclass(frozen=True, slots=True)
class MarketOrderConstraints:
    """Known amount, price and quote-cost bounds for one CCXT market."""

    active: bool | None
    min_amount: Decimal | None
    max_amount: Decimal | None
    min_price: Decimal | None
    max_price: Decimal | None
    min_cost: Decimal | None
    max_cost: Decimal | None

    @classmethod
    def from_ccxt_market(cls, market: Mapping[str, Any]) -> MarketOrderConstraints:
        if not isinstance(market, Mapping):
            raise TypeError("market must be a mapping")
        limits = market.get("limits") or {}
        if not isinstance(limits, Mapping):
            raise TypeError("market.limits must be a mapping")
        amount = limits.get("amount") or {}
        price = limits.get("price") or {}
        cost = limits.get("cost") or {}
        if not all(isinstance(item, Mapping) for item in (amount, price, cost)):
            raise TypeError("amount, price and cost limits must be mappings")
        active = market.get("active")
        if active is not None and not isinstance(active, bool):
            raise ValueError("market.active must be a boolean when supplied")
        return cls(
            active=active,
            min_amount=_positive_decimal(amount.get("min"), "limits.amount.min"),
            max_amount=_positive_decimal(amount.get("max"), "limits.amount.max"),
            min_price=_positive_decimal(price.get("min"), "limits.price.min"),
            max_price=_positive_decimal(price.get("max"), "limits.price.max"),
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
    contract_multiplier: Decimal = Decimal(1),
) -> OrderConstraintResult:
    """Check proposed values against known market bounds.

    For Spot, contract_multiplier is one. For linear derivatives, it is the
    venue's base-asset contract size. Inverse derivatives require a separate
    notional model and must not be passed to this linear calculation.
    """
    if not isinstance(amount, Decimal) or not amount.is_finite() or amount <= 0:
        raise ValueError("amount must be a finite positive Decimal")
    if not isinstance(price, Decimal) or not price.is_finite() or price <= 0:
        raise ValueError("price must be a finite positive Decimal")
    if not isinstance(require_known_minima, bool):
        raise TypeError("require_known_minima must be a boolean")
    if (
        not isinstance(contract_multiplier, Decimal)
        or not contract_multiplier.is_finite()
        or contract_multiplier <= 0
    ):
        raise ValueError("contract_multiplier must be a finite positive Decimal")

    constraints = MarketOrderConstraints.from_ccxt_market(market)
    cost = amount * price * contract_multiplier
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

    if constraints.min_price is not None and price < constraints.min_price:
        violations.append("price_below_minimum")
    if constraints.max_price is not None and price > constraints.max_price:
        violations.append("price_above_maximum")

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
