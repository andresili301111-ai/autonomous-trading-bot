"""Execution-independent perpetual funding analytics."""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from collections.abc import Iterable


@dataclass(frozen=True, slots=True)
class FundingAnalysis:
    current_rate: float
    baseline_mean: float
    baseline_std: float
    z_score: float
    classification: str
    crowding: str
    side_effect: str
    sample_count: int


def analyze_funding(current_rate: float, historical_rates: Iterable[float], *,
                    side: str | None = None, elevated_z: float = 1.5,
                    extreme_z: float = 2.5, min_std: float = 1e-8) -> FundingAnalysis:
    """Compare current funding with prior observations (current excluded)."""
    values = []
    for value in historical_rates:
        number = float(value)
        if math.isfinite(number):
            values.append(number)
    current = float(current_rate)
    if not math.isfinite(current):
        raise ValueError("current_rate must be finite")
    if (
        not all(math.isfinite(value) for value in (min_std, elevated_z, extreme_z))
        or min_std <= 0
        or elevated_z < 0
        or extreme_z < elevated_z
    ):
        raise ValueError("invalid funding thresholds")
    if side is not None and not isinstance(side, str):
        raise ValueError("side must be LONG, SHORT, or None")
    mean = statistics.fmean(values) if values else 0.0
    std = statistics.pstdev(values) if len(values) >= 2 else 0.0
    has_baseline = len(values) >= 2
    z_score = (current - mean) / max(std, min_std) if has_baseline else 0.0
    magnitude = abs(z_score)
    classification = (
        "INSUFFICIENT_HISTORY" if not has_baseline else
        "EXTREME" if magnitude >= extreme_z else
        "ELEVATED" if magnitude >= elevated_z else
        "NORMAL"
    )
    crowding = "LONGS_PAY" if current > 0 else "SHORTS_PAY" if current < 0 else "BALANCED"
    normalized_side = (side or "").upper()
    if normalized_side not in {"", "LONG", "SHORT"}:
        raise ValueError("side must be LONG, SHORT, or None")
    adverse = ((normalized_side == "LONG" and current > 0) or
               (normalized_side == "SHORT" and current < 0))
    favorable = ((normalized_side == "LONG" and current < 0) or
                 (normalized_side == "SHORT" and current > 0))
    effect = ("UNSPECIFIED" if not normalized_side else "ADVERSE" if adverse else
              "FAVORABLE" if favorable else "NEUTRAL")
    return FundingAnalysis(current, mean, std, z_score, classification,
                           crowding, effect, len(values))


def analyze_funding_series(rates: Iterable[float]) -> tuple[FundingAnalysis, ...]:
    """Analyze each observation using only earlier observations as baseline."""
    clean = []
    for value in rates:
        number = float(value)
        if math.isfinite(number):
            clean.append(number)
    return tuple(analyze_funding(rate, clean[:index])
                 for index, rate in enumerate(clean))
