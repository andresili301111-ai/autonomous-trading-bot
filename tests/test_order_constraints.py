from decimal import Decimal

import pytest

from autotrader.order_constraints import (
    MarketOrderConstraints,
    check_order_constraints,
)


def test_market_constraints_parse_ccxt_limits():
    constraints = MarketOrderConstraints.from_ccxt_market({
        "active": True,
        "limits": {
            "amount": {"min": "0.01", "max": "10"},
            "cost": {"min": "5", "max": "1000"},
        },
    })
    assert constraints.min_amount == Decimal("0.01")
    assert constraints.max_amount == Decimal(10)
    assert constraints.min_cost == Decimal(5)
    assert constraints.max_cost == Decimal(1000)


def test_order_within_all_known_bounds_is_accepted():
    result = check_order_constraints(
        {"active": True, "limits": {
            "amount": {"min": "0.01", "max": "2"},
            "cost": {"min": "5", "max": "500"},
        }},
        amount=Decimal("0.1"),
        price=Decimal(100),
    )
    assert result.accepted
    assert result.violations == ()
    assert result.estimated_cost == Decimal(10)


@pytest.mark.parametrize(
    ("amount", "price", "expected"),
    [
        ("0.001", "100", "amount_below_minimum"),
        ("3", "100", "amount_above_maximum"),
        ("0.1", "10", "cost_below_minimum"),
        ("0.1", "6000", "cost_above_maximum"),
    ],
)
def test_order_outside_known_bounds_is_rejected(amount, price, expected):
    result = check_order_constraints(
        {"active": True, "limits": {
            "amount": {"min": "0.01", "max": "2"},
            "cost": {"min": "5", "max": "500"},
        }},
        amount=Decimal(amount),
        price=Decimal(price),
    )
    assert not result.accepted
    assert expected in result.violations


def test_inactive_market_is_rejected():
    result = check_order_constraints(
        {"active": False, "limits": {
            "amount": {"min": "0.01"},
            "cost": {"min": "5"},
        }},
        amount=Decimal(1),
        price=Decimal(10),
    )
    assert not result.accepted
    assert "market_inactive" in result.violations


def test_missing_minima_fail_closed_by_default():
    result = check_order_constraints(
        {"active": True},
        amount=Decimal(1),
        price=Decimal(10),
    )
    assert not result.accepted
    assert set(result.violations) == {"min_amount_unknown", "min_cost_unknown"}
    assert set(result.unknown_constraints) == {"min_amount", "min_cost"}


def test_missing_minima_can_be_reported_without_rejecting():
    result = check_order_constraints(
        {"active": True},
        amount=Decimal(1),
        price=Decimal(10),
        require_known_minima=False,
    )
    assert result.accepted
    assert result.violations == ()
    assert set(result.unknown_constraints) == {"min_amount", "min_cost"}


@pytest.mark.parametrize(
    ("value", "error"),
    [
        (0, ValueError),
        (-1, ValueError),
        ("NaN", ValueError),
        ("Infinity", ValueError),
        (True, TypeError),
        (1.5, TypeError),
    ],
)
def test_market_limit_values_reject_invalid_or_binary_float_values(value, error):
    with pytest.raises(error):
        MarketOrderConstraints.from_ccxt_market({
            "limits": {"amount": {"min": value}},
        })


@pytest.mark.parametrize("amount,price", [
    (Decimal(0), Decimal(1)),
    (Decimal(1), Decimal(-1)),
    (Decimal("NaN"), Decimal(1)),
])
def test_order_values_must_be_finite_and_positive(amount, price):
    with pytest.raises(ValueError):
        check_order_constraints(
            {"active": True, "limits": {
                "amount": {"min": "0.01"},
                "cost": {"min": "1"},
            }},
            amount=amount,
            price=price,
        )



def test_price_limits_are_enforced():
    result = check_order_constraints(
        {"active": True, "limits": {
            "amount": {"min": "0.01"},
            "price": {"min": "10", "max": "100"},
            "cost": {"min": "1"},
        }},
        amount=Decimal("0.1"),
        price=Decimal(101),
    )
    assert not result.accepted
    assert "price_above_maximum" in result.violations


def test_linear_contract_multiplier_is_included_in_quote_notional():
    result = check_order_constraints(
        {"active": True, "limits": {
            "amount": {"min": "1"},
            "cost": {"min": "5", "max": "100"},
        }},
        amount=Decimal(1),
        price=Decimal(50000),
        contract_multiplier=Decimal("0.001"),
    )
    assert result.accepted
    assert result.estimated_cost == Decimal(50)
