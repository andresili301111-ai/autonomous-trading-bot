import pytest

from autotrader.derivative_data import (
    SUPPORTED_CURRENCIES,
    SUPPORTED_KINDS,
    OKX_PRODUCT_TYPES,
    validate_derivative_query,
)


def test_deribit_derivative_feed_is_explicitly_scoped():
    assert SUPPORTED_CURRENCIES == ("BTC", "ETH", "USDC")
    assert SUPPORTED_KINDS == ("future", "option")


def test_deribit_query_normalizes_and_accepts_supported_inputs():
    assert validate_derivative_query(" btc ", "OPTION", 50) == ("BTC", "option", 50)


@pytest.mark.parametrize(
    ("currency", "kind", "limit"),
    [("DOGE", "option", 10), ("BTC", "perpetual", 10), ("BTC", "future", 201), ("BTC", "future", True)],
)
def test_deribit_query_rejects_unsupported_inputs(currency, kind, limit):
    with pytest.raises(ValueError):
        validate_derivative_query(currency, kind, limit)

def test_okx_product_types_are_explicit():
    assert OKX_PRODUCT_TYPES == {"future": "FUTURES", "option": "OPTION", "perpetual": "SWAP"}
