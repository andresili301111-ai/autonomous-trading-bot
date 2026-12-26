import pytest

from autotrader.derivative_data import OKX_PRODUCT_TYPES, validate_okx_query


def test_okx_product_types_are_explicit():
    assert OKX_PRODUCT_TYPES == {"future": "FUTURES", "option": "OPTION", "perpetual": "SWAP"}


def test_okx_query_normalizes_and_accepts_supported_inputs():
    assert validate_okx_query("OPTION", " btc-usd ", 50) == ("option", "BTC-USD", 50)


@pytest.mark.parametrize(
    ("kind", "family", "limit"),
    [("delivery", "BTC-USD", 10), ("option", "", 10), ("future", "BTC-USD", 201), ("future", "BTC-USD", True)],
)
def test_okx_query_rejects_unsupported_inputs(kind, family, limit):
    with pytest.raises(ValueError):
        validate_okx_query(kind, family, limit)
