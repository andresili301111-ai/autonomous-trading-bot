from math import isclose

import pytest

from autotrader.derivatives import (
    InverseFuture,
    LinearFuture,
    accrued_borrow_interest,
    american_option_crr,
    implied_volatility_black_scholes_merton,
    OptionRight,
    PositionSide,
    aggregate_option_greeks,
    annualized_basis,
    black_scholes_merton,
    black76,
    implied_volatility_black76,
    second_order_option_stress_pnl,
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

def test_black_scholes_merton_matches_standard_atm_call_reference():
    result = black_scholes_merton(100, 100, 1, 0.2, 0.05, 0.0, "call")
    assert isclose(result.price, 10.4505835722, rel_tol=1e-8)
    assert 0 < result.delta < 1
    assert result.gamma > 0 and result.vega > 0
    assert result.rho > 0


def test_option_greeks_aggregate_long_and_short_positions_and_stress():
    exposure = aggregate_option_greeks([
        {"quantity": 2, "multiplier": 1, "delta": 0.5, "gamma": 0.02, "vega": 10, "theta_per_year": -5, "rho": 2},
        {"quantity": -1, "multiplier": 1, "delta": 0.2, "gamma": 0.01, "vega": 4, "theta_per_year": -2, "rho": 1},
    ])
    assert isclose(exposure.delta, 0.8)
    assert isclose(exposure.gamma, 0.03)
    assert exposure.vega == 16
    pnl = second_order_option_stress_pnl(exposure, -5, 0.1, 1, 0.01)
    assert pnl < 0


def test_option_greeks_reject_missing_or_invalid_inputs():
    with pytest.raises(ValueError, match="invalid option position"):
        aggregate_option_greeks([{"quantity": 1, "multiplier": 1}])



def test_american_call_without_dividends_converges_to_european_bsm():
    american = american_option_crr(100, 100, 1, 0.2, 0.05, 0.0, "call", steps=400)
    european = black_scholes_merton(100, 100, 1, 0.2, 0.05, 0.0, "call")
    assert isclose(american.price, european.price, abs_tol=0.03)
    assert american.delta > 0
    assert american.gamma > 0
    assert american.vega > 0
    assert american.steps == 400


def test_american_put_captures_early_exercise_value():
    american = american_option_crr(100, 100, 1, 0.2, 0.08, 0.0, "put", steps=300)
    european = black_scholes_merton(100, 100, 1, 0.2, 0.08, 0.0, "put")
    assert american.price >= european.price
    assert american.price > 0


@pytest.mark.parametrize("steps", [True, 0, 24, 401])
def test_american_tree_rejects_invalid_step_counts(steps):
    with pytest.raises(ValueError, match="steps"):
        american_option_crr(100, 100, 1, 0.2, 0.05, 0, "call", steps=steps)


@pytest.mark.parametrize("right", ["call", "put"])
def test_bsm_implied_volatility_round_trip(right):
    market_price = black_scholes_merton(120, 110, 0.8, 0.47, 0.03, 0.01, right).price
    solved = implied_volatility_black_scholes_merton(
        market_price, 120, 110, 0.8, 0.03, 0.01, right
    )
    assert isclose(solved, 0.47, rel_tol=1e-8)


def test_bsm_implied_volatility_rejects_arbitrage_violating_quote():
    with pytest.raises(ValueError, match="no-arbitrage"):
        implied_volatility_black_scholes_merton(200, 100, 100, 1, 0.05, 0, "call")


@pytest.mark.parametrize("rate", [float("nan"), float("inf"), float("-inf")])
def test_black76_implied_volatility_rejects_non_finite_rate(rate):
    with pytest.raises(ValueError, match="risk_free_rate"):
        implied_volatility_black76(7.9655674554, 100, 100, 1, rate, "call")


@pytest.mark.parametrize("iterations", [True, 0, -1, 1.5, "10"])
def test_black76_implied_volatility_rejects_invalid_iteration_count(iterations):
    with pytest.raises(ValueError, match="max_iterations"):
        implied_volatility_black76(
            7.9655674554, 100, 100, 1, 0.0, "call",
            max_iterations=iterations,
        )
