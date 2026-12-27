from math import isclose

import pytest

from autotrader.portfolio_risk import (
    annualized_portfolio_volatility,
    correlation_matrix,
    covariance_matrix,
    historical_var_cvar,
    portfolio_variance,
    sample_covariance,
)


def test_sample_covariance_and_matrix_are_consistent():
    a = [0.01, -0.02, 0.03, 0.02]
    b = [0.02, -0.01, 0.04, 0.01]
    assert sample_covariance(a, b) > 0
    matrix = covariance_matrix([a, b])
    assert isclose(matrix[0][1], matrix[1][0])
    assert matrix[0][0] > 0


def test_portfolio_variance_and_annualized_volatility():
    cov = ((0.01, 0.002), (0.002, 0.04))
    variance = portfolio_variance([0.5, 0.5], cov)
    assert isclose(variance, 0.0135)
    assert isclose(annualized_portfolio_volatility([0.5, 0.5], cov, 252), (0.0135 * 252) ** 0.5)


def test_historical_var_and_expected_shortfall_use_tail_losses():
    result = historical_var_cvar([0.01, 0.0, -0.02, -0.04, 0.02], 0.8)
    assert result["var"] == 0.02
    assert result["expected_shortfall"] == 0.03


def test_bad_alignment_and_weights_are_rejected():
    with pytest.raises(ValueError, match="equal lengths"):
        sample_covariance([0.1, 0.2], [0.1])
    with pytest.raises(ValueError, match="dimensions"):
        portfolio_variance([1.0], [[0.1, 0.0], [0.0, 0.1]])
    with pytest.raises(ValueError, match="aligned"):
        covariance_matrix([[0.1, 0.2], [0.1, 0.2, 0.3]])


def test_correlation_matrix_handles_zero_variance():
    result = correlation_matrix(((0.0, 0.0), (0.0, 1.0)))
    assert result == ((1.0, 0.0), (0.0, 1.0))
