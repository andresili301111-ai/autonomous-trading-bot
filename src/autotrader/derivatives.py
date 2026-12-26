"""Deterministic derivatives mathematics; no price feed or order execution is fabricated.

Option prices and Greeks use Black-76 for European options on futures. All
inputs must be supplied by a caller from an identified market-data source or
an explicit research scenario. Rates and volatility are decimals, not percents.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from math import erf, exp, isfinite, log, pi, sqrt


class OptionRight(str, Enum):
    CALL = "call"
    PUT = "put"


class PositionSide(str, Enum):
    LONG = "long"
    SHORT = "short"


def _positive(name: str, value: float, *, allow_zero: bool = False) -> None:
    if not isfinite(value) or (value < 0 if allow_zero else value <= 0):
        qualifier = "non-negative" if allow_zero else "positive"
        raise ValueError(f"{name} must be finite and {qualifier}")


def _cdf(value: float) -> float:
    return 0.5 * (1.0 + erf(value / sqrt(2.0)))


def _pdf(value: float) -> float:
    return exp(-0.5 * value * value) / sqrt(2.0 * pi)


@dataclass(frozen=True, slots=True)
class Black76Result:
    price: float
    delta: float
    gamma: float
    vega: float
    theta_per_year: float
    rho: float
    d1: float
    d2: float


def black76(
    forward: float,
    strike: float,
    time_to_expiry_years: float,
    volatility: float,
    risk_free_rate: float,
    right: OptionRight | str,
) -> Black76Result:
    """Price a European option on a forward/futures contract.

    Vega is per 1.00 absolute volatility (1.00 = 100 vol points).
    Theta is calendar-time change per year; rho is sensitivity per 1.00 rate.
    Delta and gamma are with respect to the forward price.
    """
    _positive("forward", forward)
    _positive("strike", strike)
    _positive("time_to_expiry_years", time_to_expiry_years)
    _positive("volatility", volatility)
    if not isfinite(risk_free_rate):
        raise ValueError("risk_free_rate must be finite")
    try:
        right = OptionRight(right)
    except ValueError as error:
        raise ValueError("right must be 'call' or 'put'") from error

    root_t = sqrt(time_to_expiry_years)
    sigma_root_t = volatility * root_t
    d1 = (log(forward / strike) + 0.5 * volatility**2 * time_to_expiry_years) / sigma_root_t
    d2 = d1 - sigma_root_t
    discount = exp(-risk_free_rate * time_to_expiry_years)
    density = _pdf(d1)

    if right is OptionRight.CALL:
        price = discount * (forward * _cdf(d1) - strike * _cdf(d2))
        delta = discount * _cdf(d1)
    else:
        price = discount * (strike * _cdf(-d2) - forward * _cdf(-d1))
        delta = -discount * _cdf(-d1)

    gamma = discount * density / (forward * sigma_root_t)
    vega = discount * forward * density * root_t
    theta = risk_free_rate * price - discount * forward * density * volatility / (2.0 * root_t)
    rho = -time_to_expiry_years * price
    return Black76Result(price, delta, gamma, vega, theta, rho, d1, d2)


@dataclass(frozen=True, slots=True)
class BlackScholesResult:
    price: float
    delta: float
    gamma: float
    vega: float
    theta_per_year: float
    rho: float
    d1: float
    d2: float


def black_scholes_merton(
    spot: float,
    strike: float,
    time_to_expiry_years: float,
    volatility: float,
    risk_free_rate: float,
    dividend_yield: float,
    right: OptionRight | str,
) -> BlackScholesResult:
    """European option on spot with continuous dividend/carry yield."""
    _positive("spot", spot)
    _positive("strike", strike)
    _positive("time_to_expiry_years", time_to_expiry_years)
    _positive("volatility", volatility)
    if not isfinite(risk_free_rate) or not isfinite(dividend_yield):
        raise ValueError("rates must be finite")
    right = OptionRight(right)
    root_t = sqrt(time_to_expiry_years)
    sigma_root_t = volatility * root_t
    d1 = (
        log(spot / strike)
        + (risk_free_rate - dividend_yield + 0.5 * volatility**2) * time_to_expiry_years
    ) / sigma_root_t
    d2 = d1 - sigma_root_t
    discount_r = exp(-risk_free_rate * time_to_expiry_years)
    discount_q = exp(-dividend_yield * time_to_expiry_years)
    density = _pdf(d1)
    common_theta = -spot * discount_q * density * volatility / (2.0 * root_t)
    if right is OptionRight.CALL:
        price = spot * discount_q * _cdf(d1) - strike * discount_r * _cdf(d2)
        delta = discount_q * _cdf(d1)
        theta = common_theta + dividend_yield * spot * discount_q * _cdf(d1) - risk_free_rate * strike * discount_r * _cdf(d2)
        rho = strike * time_to_expiry_years * discount_r * _cdf(d2)
    else:
        price = strike * discount_r * _cdf(-d2) - spot * discount_q * _cdf(-d1)
        delta = discount_q * (_cdf(d1) - 1.0)
        theta = common_theta - dividend_yield * spot * discount_q * _cdf(-d1) + risk_free_rate * strike * discount_r * _cdf(-d2)
        rho = -strike * time_to_expiry_years * discount_r * _cdf(-d2)
    gamma = discount_q * density / (spot * sigma_root_t)
    vega = spot * discount_q * density * root_t
    return BlackScholesResult(price, delta, gamma, vega, theta, rho, d1, d2)


@dataclass(frozen=True, slots=True)
class OptionGreeksExposure:
    delta: float
    gamma: float
    vega: float
    theta_per_day: float
    rho: float

    def __post_init__(self) -> None:
        if any(not isfinite(value) for value in (
            self.delta, self.gamma, self.vega, self.theta_per_day, self.rho
        )):
            raise ValueError("option Greek exposures must be finite")


def aggregate_option_greeks(positions: list[dict]) -> OptionGreeksExposure:
    """Aggregate provider/model Greeks using signed quantity and contract multiplier.

    Each position must supply quantity (positive long, negative short), multiplier,
    delta, gamma, vega, theta_per_year and rho. Greeks retain their model units.
    """
    totals = {"delta": 0.0, "gamma": 0.0, "vega": 0.0, "theta_per_year": 0.0, "rho": 0.0}
    if not positions:
        raise ValueError("at least one option position is required")
    for index, position in enumerate(positions):
        try:
            quantity = float(position["quantity"])
            multiplier = float(position["multiplier"])
            if not isfinite(quantity) or quantity == 0:
                raise ValueError("quantity must be finite and non-zero")
            _positive("multiplier", multiplier)
            for greek in ("delta", "gamma", "vega", "theta_per_year", "rho"):
                value = float(position[greek])
                if not isfinite(value):
                    raise ValueError(f"{greek} must be finite")
                totals[greek] += quantity * multiplier * value
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"invalid option position at index {index}: {error}") from error
    return OptionGreeksExposure(
        delta=totals["delta"],
        gamma=totals["gamma"],
        vega=totals["vega"],
        theta_per_day=totals["theta_per_year"] / 365.0,
        rho=totals["rho"],
    )


def second_order_option_stress_pnl(
    exposure: OptionGreeksExposure,
    underlying_change: float,
    volatility_change: float,
    elapsed_days: float,
    rate_change: float = 0.0,
) -> float:
    """Local Greek approximation; not a full repricing or liquidation estimate."""
    values = (underlying_change, volatility_change, rate_change)
    if any(not isfinite(value) for value in values):
        raise ValueError("stress shocks must be finite")
    _positive("elapsed_days", elapsed_days, allow_zero=True)
    return (
        exposure.delta * underlying_change
        + 0.5 * exposure.gamma * underlying_change**2
        + exposure.vega * volatility_change
        + exposure.theta_per_day * elapsed_days
        + exposure.rho * rate_change
    )


def implied_volatility_black76(
    market_price: float,
    forward: float,
    strike: float,
    time_to_expiry_years: float,
    risk_free_rate: float,
    right: OptionRight | str,
    *,
    tolerance: float = 1e-10,
    max_iterations: int = 200,
    max_volatility: float = 8.0,
) -> float:
    """Invert Black-76 by bounded bisection; rejects prices outside no-arbitrage bounds."""
    _positive("market_price", market_price, allow_zero=True)
    _positive("forward", forward)
    _positive("strike", strike)
    _positive("time_to_expiry_years", time_to_expiry_years)
    _positive("tolerance", tolerance)
    _positive("max_volatility", max_volatility)
    if not isfinite(risk_free_rate):
        raise ValueError("risk_free_rate must be finite")
    if isinstance(max_iterations, bool) or not isinstance(max_iterations, int) or max_iterations < 1:
        raise ValueError("max_iterations must be a positive integer")
    right = OptionRight(right)
    discount = exp(-risk_free_rate * time_to_expiry_years)
    lower = discount * max(forward - strike, 0.0) if right is OptionRight.CALL else discount * max(strike - forward, 0.0)
    upper = discount * (forward if right is OptionRight.CALL else strike)
    if market_price < lower - tolerance or market_price >= upper:
        raise ValueError("market_price is outside Black-76 no-arbitrage bounds")
    low, high = 1e-8, max_volatility
    high_price = black76(forward, strike, time_to_expiry_years, high, risk_free_rate, right).price
    if high_price < market_price:
        raise ValueError("implied volatility exceeds configured search bound")
    for _ in range(max_iterations):
        mid = (low + high) / 2.0
        model_price = black76(forward, strike, time_to_expiry_years, mid, risk_free_rate, right).price
        if abs(model_price - market_price) <= tolerance:
            return mid
        if model_price < market_price:
            low = mid
        else:
            high = mid
    result = (low + high) / 2.0
    if abs(black76(forward, strike, time_to_expiry_years, result, risk_free_rate, right).price - market_price) > tolerance * 10:
        raise ArithmeticError("implied-volatility solver did not converge")
    return result


@dataclass(frozen=True, slots=True)
class LinearFuture:
    """Linear futures contract; multiplier is quote currency per price point/contract."""
    multiplier: float
    quantity: float
    side: PositionSide | str

    def __post_init__(self) -> None:
        _positive("multiplier", self.multiplier)
        _positive("quantity", self.quantity)
        object.__setattr__(self, "side", PositionSide(self.side))

    def pnl(self, entry_price: float, exit_price: float) -> float:
        _positive("entry_price", entry_price)
        _positive("exit_price", exit_price)
        sign = 1.0 if self.side is PositionSide.LONG else -1.0
        return sign * self.quantity * self.multiplier * (exit_price - entry_price)

    def funding_cashflow(self, mark_price: float, funding_rate: float) -> float:
        """Cashflow paid/received at funding time; positive rate means longs pay."""
        _positive("mark_price", mark_price)
        if not isfinite(funding_rate):
            raise ValueError("funding_rate must be finite")
        sign = 1.0 if self.side is PositionSide.LONG else -1.0
        return -sign * self.quantity * self.multiplier * mark_price * funding_rate


@dataclass(frozen=True, slots=True)
class InverseFuture:
    """Inverse USD-face-value futures; PnL and funding settle in base currency."""
    contract_value_usd: float
    quantity: float
    side: PositionSide | str

    def __post_init__(self) -> None:
        _positive("contract_value_usd", self.contract_value_usd)
        _positive("quantity", self.quantity)
        object.__setattr__(self, "side", PositionSide(self.side))

    def pnl_base_currency(self, entry_price: float, exit_price: float) -> float:
        _positive("entry_price", entry_price)
        _positive("exit_price", exit_price)
        sign = 1.0 if self.side is PositionSide.LONG else -1.0
        return sign * self.quantity * self.contract_value_usd * (1.0 / entry_price - 1.0 / exit_price)

    def funding_cashflow_base_currency(self, mark_price: float, funding_rate: float) -> float:
        _positive("mark_price", mark_price)
        if not isfinite(funding_rate):
            raise ValueError("funding_rate must be finite")
        sign = 1.0 if self.side is PositionSide.LONG else -1.0
        return -sign * self.quantity * self.contract_value_usd / mark_price * funding_rate


def accrued_borrow_interest(
    principal: float, annual_rate: float, elapsed_days: float, *, day_count: float = 365.0
) -> float:
    """Simple accrued interest for a spot-margin borrow, excluding exchange fees."""
    _positive("principal", principal)
    _positive("elapsed_days", elapsed_days, allow_zero=True)
    _positive("day_count", day_count)
    if not isfinite(annual_rate) or annual_rate < 0:
        raise ValueError("annual_rate must be finite and non-negative")
    return principal * annual_rate * elapsed_days / day_count


def annualized_basis(spot: float, future: float, days_to_expiry: float) -> float:
    """Simple annualized futures basis; returns decimal rate, not percent."""
    _positive("spot", spot)
    _positive("future", future)
    _positive("days_to_expiry", days_to_expiry)
    return (future / spot - 1.0) * (365.0 / days_to_expiry)


def isolated_liquidation_buffer(
    equity: float, maintenance_margin_rate: float, position_notional: float
) -> float:
    """Return equity surplus over maintenance margin, not an exchange liquidation price.

    Venue liquidation prices depend on tiers, fees, funding, collateral haircuts,
    mark/index methodology and position mode. This function intentionally does
    not guess those venue-specific rules.
    """
    _positive("equity", equity, allow_zero=True)
    _positive("maintenance_margin_rate", maintenance_margin_rate, allow_zero=True)
    _positive("position_notional", position_notional, allow_zero=True)
    if maintenance_margin_rate >= 1:
        raise ValueError("maintenance_margin_rate must be below 1")
    return equity - maintenance_margin_rate * position_notional

@dataclass(frozen=True, slots=True)
class AmericanOptionResult:
    """CRR binomial price and finite-difference Greeks for an American option."""
    price: float
    delta: float
    gamma: float
    vega: float
    theta_per_year: float
    rho: float
    steps: int
    exercise_style: str = "american"


def _crr_american_price(
    spot: float,
    strike: float,
    time_to_expiry_years: float,
    volatility: float,
    risk_free_rate: float,
    dividend_yield: float,
    right: OptionRight,
    steps: int,
) -> float:
    root_dt = sqrt(time_to_expiry_years / steps)
    up = exp(volatility * root_dt)
    down = 1.0 / up
    growth = exp((risk_free_rate - dividend_yield) * time_to_expiry_years / steps)
    denominator = up - down
    probability = (growth - down) / denominator
    if not 0.0 <= probability <= 1.0:
        raise ValueError(
            "CRR risk-neutral probability is outside [0, 1]; increase steps or review inputs"
        )
    discount = exp(-risk_free_rate * time_to_expiry_years / steps)
    sign = 1.0 if right is OptionRight.CALL else -1.0
    values = [
        max(sign * (spot * (up ** j) * (down ** (steps - j)) - strike), 0.0)
        for j in range(steps + 1)
    ]
    for level in range(steps - 1, -1, -1):
        for node in range(level + 1):
            continuation = discount * (
                probability * values[node + 1]
                + (1.0 - probability) * values[node]
            )
            node_spot = spot * (up ** node) * (down ** (level - node))
            exercise = max(sign * (node_spot - strike), 0.0)
            values[node] = max(exercise, continuation)
    return values[0]


def american_option_crr(
    spot: float,
    strike: float,
    time_to_expiry_years: float,
    volatility: float,
    risk_free_rate: float,
    dividend_yield: float,
    right: OptionRight | str,
    *,
    steps: int = 200,
) -> AmericanOptionResult:
    """Price an American vanilla option with early exercise using CRR.

    Greeks are central finite differences of the same tree model. Volatility
    and rates are decimals. This is a model price, not an exchange quote.
    """
    _positive("spot", spot)
    _positive("strike", strike)
    _positive("time_to_expiry_years", time_to_expiry_years)
    _positive("volatility", volatility)
    if not isfinite(risk_free_rate) or not isfinite(dividend_yield):
        raise ValueError("rates must be finite")
    if isinstance(steps, bool) or not isinstance(steps, int) or not 25 <= steps <= 400:
        raise ValueError("steps must be an integer from 25 to 400")
    right = OptionRight(right)

    def price(s=spot, t=time_to_expiry_years, v=volatility, r=risk_free_rate):
        return _crr_american_price(
            s, strike, t, v, r, dividend_yield, right, steps
        )

    base = price()
    spot_bump = spot * 1e-4
    vol_bump = min(1e-4, volatility / 2.0)
    rate_bump = 1e-4
    time_bump = min(1e-4, time_to_expiry_years / 2.0)
    up_spot, down_spot = price(s=spot + spot_bump), price(s=spot - spot_bump)
    delta = (up_spot - down_spot) / (2.0 * spot_bump)
    gamma = (up_spot - 2.0 * base + down_spot) / (spot_bump**2)
    vega = (price(v=volatility + vol_bump) - price(v=volatility - vol_bump)) / (2.0 * vol_bump)
    theta = -(
        price(t=time_to_expiry_years + time_bump)
        - price(t=time_to_expiry_years - time_bump)
    ) / (2.0 * time_bump)
    rho = (price(r=risk_free_rate + rate_bump) - price(r=risk_free_rate - rate_bump)) / (2.0 * rate_bump)
    return AmericanOptionResult(base, delta, gamma, vega, theta, rho, steps)


def implied_volatility_black_scholes_merton(
    market_price: float,
    spot: float,
    strike: float,
    time_to_expiry_years: float,
    risk_free_rate: float,
    dividend_yield: float,
    right: OptionRight | str,
    *,
    tolerance: float = 1e-10,
    max_iterations: int = 200,
    max_volatility: float = 8.0,
) -> float:
    """Invert European BSM price by bounded bisection with no-arbitrage checks."""
    _positive("market_price", market_price, allow_zero=True)
    _positive("spot", spot)
    _positive("strike", strike)
    _positive("time_to_expiry_years", time_to_expiry_years)
    _positive("tolerance", tolerance)
    _positive("max_volatility", max_volatility)
    if not isfinite(risk_free_rate) or not isfinite(dividend_yield):
        raise ValueError("rates must be finite")
    if isinstance(max_iterations, bool) or not isinstance(max_iterations, int) or max_iterations < 1:
        raise ValueError("max_iterations must be a positive integer")
    right = OptionRight(right)
    discount_r = exp(-risk_free_rate * time_to_expiry_years)
    discount_q = exp(-dividend_yield * time_to_expiry_years)
    if right is OptionRight.CALL:
        lower = max(spot * discount_q - strike * discount_r, 0.0)
        upper = spot * discount_q
    else:
        lower = max(strike * discount_r - spot * discount_q, 0.0)
        upper = strike * discount_r
    if market_price < lower - tolerance or market_price >= upper:
        raise ValueError("market_price is outside BSM no-arbitrage bounds")

    low, high = 1e-8, max_volatility
    high_price = black_scholes_merton(
        spot, strike, time_to_expiry_years, high,
        risk_free_rate, dividend_yield, right,
    ).price
    if high_price < market_price:
        raise ValueError("implied volatility exceeds configured search bound")
    for _ in range(max_iterations):
        mid = (low + high) / 2.0
        model_price = black_scholes_merton(
            spot, strike, time_to_expiry_years, mid,
            risk_free_rate, dividend_yield, right,
        ).price
        if abs(model_price - market_price) <= tolerance:
            return mid
        if model_price < market_price:
            low = mid
        else:
            high = mid
    result = (low + high) / 2.0
    final_price = black_scholes_merton(
        spot, strike, time_to_expiry_years, result,
        risk_free_rate, dividend_yield, right,
    ).price
    if abs(final_price - market_price) > tolerance * 10:
        raise ArithmeticError("BSM implied-volatility solver did not converge")
    return result

