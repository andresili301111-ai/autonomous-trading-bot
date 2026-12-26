import pytest

from autotrader.derivative_data import (
    SUPPORTED_CURRENCIES,
    SUPPORTED_KINDS,
)


def test_deribit_derivative_feed_is_explicitly_scoped():
    assert SUPPORTED_CURRENCIES == ("BTC", "ETH", "USDC")
    assert SUPPORTED_KINDS == ("future", "option")


def test_deribit_api_does_not_claim_authenticated_account_access():
    # The market-data adapter is deliberately public/read-only. Authenticated
    # positions and orders require a separate, explicitly authorized adapter.
    assert "private" not in SUPPORTED_KINDS
