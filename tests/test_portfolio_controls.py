from decimal import Decimal

import pytest

from autotrader.portfolio_controls import (
    OrderProposal,
    PortfolioRiskEngine,
    PortfolioRiskPolicy,
    PortfolioState,
    RiskMode,
)


def policy(**overrides):
    values = {
        "max_order_notional": Decimal("5000"),
        "max_gross_exposure": Decimal("20000"),
        "max_leverage": Decimal("3"),
        "max_margin_utilization": Decimal("0.65"),
        "max_daily_loss_fraction": Decimal("0.05"),
        "max_drawdown_fraction": Decimal("0.15"),
        "max_abs_delta_notional": Decimal("10000"),
        "max_abs_option_vega": Decimal("500"),
        "max_abs_option_gamma": Decimal("100"),
        "max_open_positions": 8,
        "allow_margin": True,
        "allow_futures": True,
        "allow_perpetuals": True,
        "allow_options": True,
    }
    values.update(overrides)
    return PortfolioRiskPolicy(**values)


def state(**overrides):
    values = {
        "equity": Decimal("10000"),
        "free_collateral": Decimal("7000"),
        "initial_margin": Decimal("1000"),
        "maintenance_margin": Decimal("300"),
        "gross_exposure": Decimal("5000"),
        "net_delta_notional": Decimal("1000"),
        "option_vega": Decimal("20"),
        "option_gamma": Decimal("2"),
        "daily_loss_fraction": Decimal("0.01"),
        "drawdown_fraction": Decimal("0.02"),
        "open_positions_count": 2,
    }
    values.update(overrides)
    return PortfolioState(**values)


def proposal(**overrides):
    values = {
        "product": "future",
        "side": "buy",
        "quantity": Decimal("1"),
        "order_notional": Decimal("1000"),
        "initial_margin_change": Decimal("200"),
        "gross_exposure_change": Decimal("1000"),
        "delta_notional_change": Decimal("1000"),
        "option_vega_change": Decimal("0"),
        "option_gamma_change": Decimal("0"),
        "current_instrument_quantity": Decimal("0"),
        "reduce_only": False,
        "opens_new_position": True,
    }
    values.update(overrides)
    return OrderProposal(**values)


def test_allows_order_within_explicit_limits_and_venue_margin_estimate():
    result = PortfolioRiskEngine(policy()).evaluate(proposal(), state())
    assert result.allowed
    assert result.mode is RiskMode.ACTIVE
    assert result.projected_gross_exposure == Decimal("6000")


def test_rejects_order_when_exchange_estimated_margin_exceeds_free_collateral():
    result = PortfolioRiskEngine(policy()).evaluate(
        proposal(initial_margin_change=Decimal("8000")), state()
    )
    assert not result.allowed
    assert "insufficient free collateral for venue-estimated initial margin" in result.reasons


def test_drawdown_switches_to_verified_reduce_only():
    engine = PortfolioRiskEngine(policy())
    stressed = state(daily_loss_fraction=Decimal("0.06"))
    opening = engine.evaluate(proposal(), stressed)
    assert not opening.allowed
    assert opening.mode is RiskMode.REDUCE_ONLY
    closing = engine.evaluate(
        proposal(
            side="sell",
            current_instrument_quantity=Decimal("2"),
            reduce_only=True,
            opens_new_position=False,
            gross_exposure_change=Decimal("-1000"),
            initial_margin_change=Decimal("-100"),
            delta_notional_change=Decimal("-1000"),
        ),
        stressed,
    )
    assert closing.allowed


def test_maintenance_margin_at_equity_halts_all_orders():
    result = PortfolioRiskEngine(policy()).evaluate(
        proposal(), state(maintenance_margin=Decimal("10000"))
    )
    assert not result.allowed
    assert result.mode is RiskMode.HALTED


def test_options_are_rejected_when_policy_disables_them():
    result = PortfolioRiskEngine(policy(allow_options=False)).evaluate(
        proposal(product="option"), state()
    )
    assert not result.allowed
    assert "options trading is disabled by policy" in result.reasons


def test_vega_limit_is_enforced_after_trade():
    result = PortfolioRiskEngine(policy(max_abs_option_vega=Decimal("50"))).evaluate(
        proposal(product="option", option_vega_change=Decimal("40")), state()
    )
    assert not result.allowed
    assert "projected absolute option vega exceeds policy limit" in result.reasons


def test_invalid_policy_limits_are_rejected():
    with pytest.raises(ValueError):
        policy(max_leverage=Decimal("0"))
    with pytest.raises(ValueError):
        policy(max_open_positions=True)

def test_signed_option_exposures_and_margin_release_are_supported():
    result = PortfolioRiskEngine(policy()).evaluate(
        proposal(
            product="option",
            side="sell",
            current_instrument_quantity=Decimal("1"),
            reduce_only=True,
            opens_new_position=False,
            initial_margin_change=Decimal("-100"),
            gross_exposure_change=Decimal("-1000"),
            delta_notional_change=Decimal("-500"),
            option_vega_change=Decimal("-40"),
            option_gamma_change=Decimal("-2"),
        ),
        state(option_vega=Decimal("-20"), option_gamma=Decimal("-1")),
    )
    assert result.projected_option_vega == Decimal("-60")
    assert result.projected_option_gamma == Decimal("-3")


def test_spot_cannot_sell_more_than_existing_inventory():
    result = PortfolioRiskEngine(policy()).evaluate(
        proposal(
            product="spot",
            side="sell",
            current_instrument_quantity=Decimal("0.1"),
            quantity=Decimal("0.2"),
        ),
        state(),
    )
    assert not result.allowed
    assert "spot sale exceeds available base-asset inventory" in result.reasons

def test_policy_rejects_non_boolean_product_permissions():
    with pytest.raises(ValueError, match="allow_options"):
        policy(allow_options="false")
