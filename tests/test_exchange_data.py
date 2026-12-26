import pytest

from autotrader.exchange_data import (
    INTERVAL_SECONDS,
    SUPPORTED_EXCHANGES,
    _dash_symbol,
    _interval_for,
)


def test_public_exchange_adapters_are_explicitly_listed():
    assert SUPPORTED_EXCHANGES == (
        "okx", "kraken", "coinbase", "mexc", "kucoin",
        "bitstamp", "gemini", "cryptocom", "gateio", "bitfinex",
    )


@pytest.mark.parametrize("exchange", SUPPORTED_EXCHANGES)
def test_all_exchange_adapters_map_supported_intervals(exchange):
    assert _interval_for(exchange, "1m")


def test_unsupported_interval_fails_instead_of_guessing():
    with pytest.raises(ValueError, match="does not support"):
        _interval_for("kraken", "3m")


@pytest.mark.parametrize(
    ("symbol", "expected"),
    [
        ("BTCUSDT", "BTC-USDT"),
        ("BTC-USD", "BTC-USD"),
        ("ETH/USDC", "ETH-USDC"),
    ],
)
def test_symbol_normalization_is_explicit(symbol, expected):
    assert _dash_symbol(symbol) == expected


def test_interval_seconds_match_real_candle_durations():
    assert INTERVAL_SECONDS["1m"] == 60
    assert INTERVAL_SECONDS["1d"] == 86400

def test_coinbase_rejects_unsupported_thirty_minute_and_four_hour_candles():
    with pytest.raises(ValueError, match="does not support"):
        _interval_for("coinbase", "30m")
    with pytest.raises(ValueError, match="does not support"):
        _interval_for("coinbase", "4h")

def test_gateio_and_bitfinex_intervals_are_mapped_to_native_api_values():
    assert _interval_for("gateio", "1m") == "1m"
    assert _interval_for("bitfinex", "1d") == "1D"
