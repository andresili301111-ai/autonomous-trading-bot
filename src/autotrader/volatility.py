"""Volatility estimators for real, caller-supplied return series.

All returns are decimals. These estimators do not source or synthesize prices.
"""
from __future__ import annotations

from collections.abc import Sequence
from math import isfinite, sqrt


def _returns(values: Sequence[float], minimum: int = 2) -> tuple[float, ...]:
    if len(values) < minimum:
        raise ValueError(f"at least {minimum} return observations are required")
    result = tuple(float(value) for value in values)
    if any(not isfinite(value) for value in result):
        raise ValueError("returns must be finite")
    return result


def sample_variance(values: Sequence[float]) -> float:
    data = _returns(values)
    mean = sum(data) / len(data)
    return sum((value - mean) ** 2 for value in data) / (len(data) - 1)


def realized_volatility(values: Sequence[float], periods_per_year: int) -> float:
    data = _returns(values)
    if isinstance(periods_per_year, bool) or not isinstance(periods_per_year, int) or periods_per_year < 1:
        raise ValueError("periods_per_year must be a positive integer")
    return sqrt(sample_variance(data) * periods_per_year)


def ewma_variance_forecast(
    values: Sequence[float], decay: float = 0.94
) -> float:
    """One-step EWMA variance forecast using sample variance as initial state."""
    data = _returns(values)
    if not isfinite(decay) or not 0 < decay < 1:
        raise ValueError("decay must be strictly between 0 and 1")
    variance = sample_variance(data)
    for observation in data:
        variance = decay * variance + (1.0 - decay) * observation**2
    return variance


def garch11_variance_forecast(
    values: Sequence[float], omega: float, alpha: float, beta: float
) -> float:
    """One-step GARCH(1,1) conditional variance forecast.

    Parameters must satisfy omega > 0, alpha >= 0, beta >= 0 and alpha+beta < 1.
    This function applies supplied calibrated parameters; it does not pretend
    to estimate parameters from an unspecified dataset.
    """
    data = _returns(values)
    if not isfinite(omega) or omega <= 0:
        raise ValueError("omega must be finite and positive")
    if any(not isfinite(x) or x < 0 for x in (alpha, beta)):
        raise ValueError("alpha and beta must be finite and non-negative")
    if alpha + beta >= 1:
        raise ValueError("GARCH parameters must satisfy alpha + beta < 1")
    variance = sample_variance(data)
    for observation in data:
        variance = omega + alpha * observation**2 + beta * variance
    return variance


def garch_conditional_variances(
    values: Sequence[float], omega: float, alpha: float, beta: float
) -> tuple[float, ...]:
    data = _returns(values)
    if not isfinite(omega) or omega <= 0:
        raise ValueError("omega must be finite and positive")
    if any(not isfinite(x) or x < 0 for x in (alpha, beta)) or alpha + beta >= 1:
        raise ValueError("GARCH parameters must satisfy omega > 0, alpha >= 0, beta >= 0, alpha + beta < 1")
    variance = sample_variance(data)
    forecasts = []
    for observation in data:
        variance = omega + alpha * observation**2 + beta * variance
        forecasts.append(variance)
    return tuple(forecasts)
