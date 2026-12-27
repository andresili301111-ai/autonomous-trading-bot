"""Dependency-free Decimal performance analytics for research backtests."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING

ZERO = Decimal(0)
ONE = Decimal(1)


@dataclass(frozen=True, slots=True)
class ReturnRiskMetrics:
    observations: int
    annualized_volatility: Decimal | None
    sharpe_ratio: Decimal | None
    sortino_ratio: Decimal | None
    historical_var: Decimal
    historical_cvar: Decimal
    max_drawdown: Decimal


def _sample_std(values: Sequence[Decimal]) -> Decimal | None:
    if len(values) < 2:
        return None
    mean = sum(values, ZERO) / Decimal(len(values))
    variance = sum(((value - mean) ** 2 for value in values), ZERO) / Decimal(len(values) - 1)
    return variance.sqrt()


def calculate_return_risk_metrics(
    equity_values: Sequence[Decimal],
    *,
    periods_per_year: int,
    risk_free_rate_per_period: Decimal,
    minimum_acceptable_return: Decimal,
    var_confidence: Decimal,
) -> ReturnRiskMetrics:
    """Calculate risk metrics from chronological, positive equity observations.

    VaR/CVaR are reported as non-negative loss magnitudes from the empirical
    lower return tail. Quantile selection uses the nearest-rank convention.
    """
    if (
        not isinstance(periods_per_year, int)
        or isinstance(periods_per_year, bool)
        or periods_per_year < 1
    ):
        raise ValueError("periods_per_year must be a positive integer")
    if not isinstance(equity_values, Sequence):
        raise TypeError("equity_values must be a sequence of Decimal values")
    if len(equity_values) < 2:
        raise ValueError("at least two equity observations are required")
    if not isinstance(risk_free_rate_per_period, Decimal):
        raise TypeError("risk_free_rate_per_period must be a Decimal")
    if not isinstance(minimum_acceptable_return, Decimal):
        raise TypeError("minimum_acceptable_return must be a Decimal")
    if not isinstance(var_confidence, Decimal):
        raise TypeError("var_confidence must be a Decimal")
    if not risk_free_rate_per_period.is_finite():
        raise ValueError("risk_free_rate_per_period must be finite")
    if not minimum_acceptable_return.is_finite():
        raise ValueError("minimum_acceptable_return must be finite")
    if not var_confidence.is_finite() or not ZERO < var_confidence < ONE:
        raise ValueError("var_confidence must be between 0 and 1")

    if any(not isinstance(value, Decimal) for value in equity_values):
        raise TypeError("equity observations must be Decimal values")
    previous = equity_values[0]
    if not previous.is_finite() or previous <= ZERO:
        raise ValueError("equity observations must be finite and positive")
    returns: list[Decimal] = []
    peak = previous
    max_drawdown = ZERO
    for current in equity_values[1:]:
        if not current.is_finite() or current <= ZERO:
            raise ValueError("equity observations must be finite and positive")
        returns.append(current / previous - ONE)
        peak = max(peak, current)
        max_drawdown = max(max_drawdown, (peak - current) / peak)
        previous = current

    volatility = _sample_std(returns)
    annualized_volatility = (
        volatility * Decimal(periods_per_year).sqrt() if volatility is not None else None
    )
    excess = [value - risk_free_rate_per_period for value in returns]
    excess_std = _sample_std(excess)
    sharpe = None
    if excess_std is not None and excess_std > ZERO:
        sharpe = (
            sum(excess, ZERO) / Decimal(len(excess))
            / excess_std * Decimal(periods_per_year).sqrt()
        )

    downside = [min(value - minimum_acceptable_return, ZERO) for value in returns]
    downside_deviation = (
        sum((value * value for value in downside), ZERO) / Decimal(len(downside))
    ).sqrt()
    sortino = None
    if downside_deviation > ZERO:
        average_excess = (
            sum((value - minimum_acceptable_return for value in returns), ZERO)
            / Decimal(len(returns))
        )
        sortino = average_excess / downside_deviation * Decimal(periods_per_year).sqrt()

    ordered = sorted(returns)
    tail_probability = ONE - var_confidence
    rank = max(
        1,
        int(
            (tail_probability * Decimal(len(ordered))).to_integral_value(
                rounding=ROUND_CEILING
            )
        ),
    )
    quantile_return = ordered[rank - 1]
    tail = [value for value in ordered if value <= quantile_return]
    var = max(ZERO, -quantile_return)
    cvar = max(ZERO, -sum(tail, ZERO) / Decimal(len(tail)))

    return ReturnRiskMetrics(
        observations=len(returns),
        annualized_volatility=annualized_volatility,
        sharpe_ratio=sharpe,
        sortino_ratio=sortino,
        historical_var=var,
        historical_cvar=cvar,
        max_drawdown=max_drawdown,
    )
