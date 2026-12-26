from math import isclose

import pytest

from autotrader.derivatives import (
    InverseFuture,
    LinearFuture,
    accrued_borrow_interest,
    OptionRight,
    PositionSide,
    annualized_basis,
    black76,
    implied_volatility_black76,
    isolated_liquidation_buffer,
)


def test_black76_call_price_and_greeks_are_finite_and_ordered():
    result = black76(100, 100, 1, 0.2, 0.0, OptionRight.CALL)
    assert isclose(result.price, 7.9655674554, rel_tol=1e-8)
    assert 0 < result.delta < 1
    assert result.gamma > 0
    assert result.vega > 0
    assert result.theta_per_year < 0
    assert result.d1 > result.d2


def test_black76_put_call_parity():
    call = black76(105, 100, 0.5, 0.35, 0.03, "call")
    put = black76(105, 100, 0.5, 0.35, 0.03, "put")
    assert isclose(call.price - put.price, __import__("math").exp(-0.015) * 5, rel_tol=1e-10)


@pytest.mark.parametrize("right", ["call", "put"])
def test_implied_volatility_round_trip(right):
    market = black76(102, 100, 0.75, 0.62, 0.04, right).price
    solved = implied_volatility_black76(market, 102, 100, 0.75, 0.04, right)
    assert isclose(solved, 0.62, rel_tol=1e-8)


def test_implied_volatility_rejects_arbitrage_violating_price():
    with pytest.raises(ValueError, match="no-arbitrage"):
        implied_volatility_black76(150, 100, 100, 1, 0, "call")


def test_linear_future_pnl_and_funding_are_signed():
    long = LinearFuture(0.001, 10, PositionSide.LONG)
    short = LinearFuture(0.001, 10, PositionSide.SHORT)
    assert isclose(long.pnl(100, 110), 0.1)
    assert isclose(short.pnl(100, 110), -0.1)
    assert long.funding_cashflow(100, 0.001) < 0
    assert short.funding_cashflow(100, 0.001) > 0


def test_basis_and_maintenance_buffer():
    assert isclose(annualized_basis(100, 101, 365), 0.01)
    assert isclose(isolated_liquidation_buffer(100, 0.05, 1000), 50)

def test_inverse_future_pnl_is_settled_in_base_currency():
    long = InverseFuture(100, 10, "long")
    short = InverseFuture(100, 10, "short")
    assert long.pnl_base_currency(10000, 11000) > 0
    assert short.pnl_base_currency(10000, 11000) < 0
    assert long.funding_cashflow_base_currency(10000, 0.001) < 0


def test_margin_borrow_interest_uses_explicit_rate_and_elapsed_time():
    assert isclose(accrued_borrow_interest(1000, 0.12, 30), 1000 * 0.12 * 30 / 365)
