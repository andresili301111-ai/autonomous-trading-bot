from decimal import Decimal

import pytest

from autotrader.analytics import calculate_return_risk_metrics


D = Decimal


def calculate(equity):
    return calculate_return_risk_metrics(
        [D(value) for value in equity],
        periods_per_year=252,
        risk_free_rate_per_period=D("0"),
        minimum_acceptable_return=D("0"),
        var_confidence=D("0.90"),
    )


def test_analytics_calculates_observations_var_cvar_and_drawdown():
    result = calculate(["100", "110", "99", "108.9"])
    assert result.observations == 3
    assert result.historical_var == D("0.1")
    assert result.historical_cvar == D("0.1")
    assert result.max_drawdown == D("0.1")
    assert result.annualized_volatility is not None
    assert result.sharpe_ratio is not None
    assert result.sortino_ratio is not None


def test_analytics_returns_none_for_undefined_zero_variance_ratios():
    result = calculate(["100", "101", "102.01"])
    assert result.annualized_volatility is not None
    assert result.sharpe_ratio is None
    assert result.sortino_ratio is None


def test_analytics_rejects_non_positive_equity():
    with pytest.raises(ValueError, match="positive"):
        calculate(["100", "0"])


def test_analytics_requires_at_least_two_equity_points():
    with pytest.raises(ValueError, match="at least two"):
        calculate(["100"])


def test_analytics_rejects_invalid_confidence():
    with pytest.raises(ValueError, match="var_confidence"):
        calculate_return_risk_metrics(
            [D("100"), D("101")],
            periods_per_year=252,
            risk_free_rate_per_period=D("0"),
            minimum_acceptable_return=D("0"),
            var_confidence=D("1"),
        )



def test_analytics_rejects_boolean_period_count_and_untyped_decimals():
    with pytest.raises(ValueError, match="positive integer"):
        calculate_return_risk_metrics(
            [D("100"), D("101")],
            periods_per_year=True,
            risk_free_rate_per_period=D("0"),
            minimum_acceptable_return=D("0"),
            var_confidence=D("0.90"),
        )
    with pytest.raises(TypeError, match="risk_free_rate_per_period"):
        calculate_return_risk_metrics(
            [D("100"), D("101")],
            periods_per_year=252,
            risk_free_rate_per_period=0.0,
            minimum_acceptable_return=D("0"),
            var_confidence=D("0.90"),
        )
    with pytest.raises(TypeError, match="equity observations"):
        calculate_return_risk_metrics(
            [100.0, 101.0],
            periods_per_year=252,
            risk_free_rate_per_period=D("0"),
            minimum_acceptable_return=D("0"),
            var_confidence=D("0.90"),
        )
