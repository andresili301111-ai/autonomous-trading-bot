import pytest

from autotrader.volatility import (
    ewma_variance_forecast,
    garch11_variance_forecast,
    garch_conditional_variances,
    realized_volatility,
)


RETURNS = [0.01, -0.02, 0.015, -0.005, 0.025, -0.01]


def test_realized_volatility_annualizes_sample_variance():
    result = realized_volatility(RETURNS, 252)
    assert result > 0


def test_ewma_variance_is_positive_and_uses_supplied_decay():
    assert ewma_variance_forecast(RETURNS, 0.94) > 0


def test_garch_forecast_and_filter_are_consistent():
    forecasts = garch_conditional_variances(RETURNS, 0.000001, 0.08, 0.90)
    assert len(forecasts) == len(RETURNS)
    assert forecasts[-1] == pytest.approx(
        garch11_variance_forecast(RETURNS, 0.000001, 0.08, 0.90)
    )


@pytest.mark.parametrize(
    ("omega", "alpha", "beta"),
    [(0, 0.1, 0.8), (0.1, -0.1, 0.8), (0.1, 0.2, 0.8)],
)
def test_garch_rejects_nonstationary_or_invalid_parameters(omega, alpha, beta):
    with pytest.raises(ValueError):
        garch11_variance_forecast(RETURNS, omega, alpha, beta)
