"""Portfolio risk statistics on caller-supplied, aligned return observations.

Returns are decimals (0.01 = 1%). This module never downloads or fabricates data.
Historical VaR uses a nearest-rank empirical loss quantile; expected shortfall
is the mean of observations at or beyond that quantile.
"""
from __future__ import annotations

from math import isfinite, sqrt
from collections.abc import Sequence


def _series(name: str, values: Sequence[float], minimum: int = 2) -> tuple[float, ...]:
    if len(values) < minimum:
        raise ValueError(f"{name} requires at least {minimum} observations")
    result = tuple(float(value) for value in values)
    if any(not isfinite(value) for value in result):
        raise ValueError(f"{name} contains a non-finite observation")
    return result


def sample_covariance(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right):
        raise ValueError("return series must have equal lengths")
    x, y = _series("left", left), _series("right", right)
    mean_x, mean_y = sum(x) / len(x), sum(y) / len(y)
    return sum((a - mean_x) * (b - mean_y) for a, b in zip(x, y)) / (len(x) - 1)


def covariance_matrix(returns: Sequence[Sequence[float]]) -> tuple[tuple[float, ...], ...]:
    if not returns:
        raise ValueError("at least one asset return series is required")
    series = tuple(_series(f"returns[{i}]", values) for i, values in enumerate(returns))
    lengths = {len(values) for values in series}
    if len(lengths) != 1:
        raise ValueError("all asset return series must be aligned and equal length")
    return tuple(tuple(sample_covariance(a, b) for b in series) for a in series)


def portfolio_variance(
    weights: Sequence[float], covariance: Sequence[Sequence[float]]
) -> float:
    n = len(weights)
    if n == 0 or len(covariance) != n or any(len(row) != n for row in covariance):
        raise ValueError("weights and covariance dimensions do not match")
    w = tuple(float(x) for x in weights)
    if any(not isfinite(x) for x in w):
        raise ValueError("weights must be finite")
    matrix = tuple(tuple(float(x) for x in row) for row in covariance)
    if any(not isfinite(x) for row in matrix for x in row):
        raise ValueError("covariance entries must be finite")
    value = sum(w[i] * matrix[i][j] * w[j] for i in range(n) for j in range(n))
    if value < -1e-12:
        raise ValueError("covariance matrix produces negative portfolio variance")
    return max(0.0, value)


def annualized_portfolio_volatility(
    weights: Sequence[float],
    covariance: Sequence[Sequence[float]],
    periods_per_year: int,
) -> float:
    if isinstance(periods_per_year, bool) or not isinstance(periods_per_year, int) or periods_per_year < 1:
        raise ValueError("periods_per_year must be a positive integer")
    return sqrt(portfolio_variance(weights, covariance) * periods_per_year)


def historical_var_cvar(
    returns: Sequence[float], confidence: float = 0.99
) -> dict[str, float | int]:
    """Historical loss VaR and expected shortfall as positive loss fractions."""
    values = _series("returns", returns)
    if not 0.5 < confidence < 1.0 or not isfinite(confidence):
        raise ValueError("confidence must be between 0.5 and 1.0")
    losses = sorted(-value for value in values)
    rank = min(len(losses) - 1, max(0, int((confidence * len(losses) + 0.999999999)) - 1))
    var = max(0.0, losses[rank])
    tail = [loss for loss in losses if loss >= losses[rank]]
    return {
        "confidence": confidence,
        "observations": len(values),
        "var": var,
        "expected_shortfall": max(0.0, sum(tail) / len(tail)),
    }


def correlation_matrix(covariance: Sequence[Sequence[float]]) -> tuple[tuple[float, ...], ...]:
    n = len(covariance)
    if n == 0 or any(len(row) != n for row in covariance):
        raise ValueError("covariance must be a non-empty square matrix")
    diagonal = [float(covariance[i][i]) for i in range(n)]
    if any(not isfinite(x) or x < 0 for x in diagonal):
        raise ValueError("variance diagonal must be finite and non-negative")
    result = []
    for i in range(n):
        row = []
        for j in range(n):
            value = float(covariance[i][j])
            if not isfinite(value):
                raise ValueError("covariance entries must be finite")
            denom = sqrt(diagonal[i] * diagonal[j])
            if denom == 0:
                row.append(1.0 if i == j else 0.0)
            else:
                row.append(max(-1.0, min(1.0, value / denom)))
        result.append(tuple(row))
    return tuple(result)
