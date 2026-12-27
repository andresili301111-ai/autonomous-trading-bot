from __future__ import annotations

import pytest

from autotrader.native import (
    StreamProcessor, available, book_imbalance, order_parameters,
    quote_event, signal_event, validate_order, validate_quote, validate_signal, version,
)


pytestmark = pytest.mark.skipif(not available(), reason="native extension is not built")


def test_native_extension_version_and_existing_imbalance() -> None:
    assert version() == "0.3.0"
    assert book_imbalance([8, 2], [3, 7]) == pytest.approx(0.0)


def test_quote_validation_and_stream_roundtrip() -> None:
    quote = quote_event(
        venue="bybit", symbol="BTC/USDT", timestamp_ns=1_800_000_000_000_000_000,
        sequence=1, bid=100.0, ask=100.1, bid_size=5, ask_size=7,
    )
    validate_quote(quote)
    stream = StreamProcessor(2)
    assert stream.push_quote(quote) is True
    assert stream.size() == 1
    items = stream.drain()
    assert items[0]["type"] == "quote"
    assert items[0]["symbol"] == "BTC/USDT"
    assert stream.size() == 0


def test_signal_validation_and_stream_roundtrip() -> None:
    signal = signal_event(
        strategy="baseline", symbol="BTC/USDT", timestamp_ns=1_800_000_000_000_000_000,
        sequence=2, side="BUY", quantity=0.01, confidence=0.8,
    )
    validate_signal(signal)
    stream = StreamProcessor()
    assert stream.push_signal(signal) is True
    item = stream.drain()[0]
    assert item["type"] == "signal"
    assert item["side"] == "BUY"


def test_stream_backpressure_is_bounded_and_counted() -> None:
    stream = StreamProcessor(1)
    quote = quote_event(
        venue="okx", symbol="ETH/USDT", timestamp_ns=1_800_000_000_000_000_000,
        sequence=1, bid=10.0, ask=10.1, bid_size=1, ask_size=1,
    )
    assert stream.push_quote(quote) is True
    assert stream.push_quote(quote) is False
    assert stream.size() == 1
    assert stream.dropped() == 1


@pytest.mark.parametrize(
    "values, message",
    [
        ({"quantity": 0.0}, "quantity"),
        ({"price": float("nan")}, "price"),
        ({"leverage": 3.0}, "leverage"),
        ({"stop_loss": 101.0}, "LONG stop_loss"),
    ],
)
def test_order_validation_rejects_invalid_parameters(values, message) -> None:
    base = {
        "venue": "bybit", "symbol": "BTC/USDT", "side": "BUY", "position_side": "LONG",
        "quantity": 0.01, "price": 100.0, "leverage": 1.0, "stop_loss": 95.0, "take_profit": 110.0,
    }
    base.update(values)
    with pytest.raises((ValueError, RuntimeError), match=message):
        validate_order(order_parameters(**base))


def test_order_validation_accepts_valid_long_and_short() -> None:
    long_order = order_parameters(
        venue="bybit", symbol="BTC/USDT", side="BUY", position_side="LONG",
        quantity=0.01, price=100.0, leverage=2.0, stop_loss=95.0, take_profit=110.0,
    )
    short_order = order_parameters(
        venue="okx", symbol="BTC/USDT", side="SELL", position_side="SHORT",
        quantity=0.01, price=100.0, leverage=1.0, stop_loss=105.0, take_profit=90.0,
    )
    validate_order(long_order)
    validate_order(short_order)


def test_quote_validation_rejects_crossed_market() -> None:
    quote = quote_event(
        venue="binance", symbol="BTC/USDT", timestamp_ns=1_800_000_000_000_000_000,
        sequence=1, bid=101.0, ask=100.0, bid_size=1, ask_size=1,
    )
    with pytest.raises((ValueError, RuntimeError), match="bid cannot exceed ask"):
        validate_quote(quote)


def test_batch_stream_ingestion_and_bounded_overflow() -> None:
    stream = StreamProcessor(2)
    quote = quote_event(
        venue="bybit", symbol="BTC/USDT", timestamp_ns=1_800_000_000_000_000_000,
        sequence=1, bid=100.0, ask=100.1, bid_size=5, ask_size=7,
    )
    assert stream.push_quotes([quote, quote, quote]) == 2
    assert stream.size() == 2
    assert stream.dropped() == 1
    assert len(stream.drain()) == 2


def test_batch_validation_is_atomic_before_enqueue() -> None:
    stream = StreamProcessor(4)
    good = quote_event(
        venue="bybit", symbol="BTC/USDT", timestamp_ns=1_800_000_000_000_000_000,
        sequence=1, bid=100.0, ask=100.1, bid_size=5, ask_size=7,
    )
    bad = quote_event(
        venue="bybit", symbol="BTC/USDT", timestamp_ns=1_800_000_000_000_000_000,
        sequence=2, bid=101.0, ask=100.1, bid_size=5, ask_size=7,
    )
    with pytest.raises((ValueError, RuntimeError), match="bid cannot exceed ask"):
        stream.push_quotes([good, bad])
    assert stream.size() == 0


def test_native_bar_validation_and_precision_preserving_roundtrip() -> None:
    from autotrader.native import bar_event, validate_bar

    bar = bar_event(
        venue="bybit",
        symbol="BTC/USDT",
        timestamp_ns=1_800_000_000_000_000_000,
        sequence=3,
        open="1.00000000000000000001",
        high="1.00000000000000000003",
        low="1.00000000000000000000",
        close="1.00000000000000000002",
        volume="0.00000000000000000009",
    )
    validate_bar(bar)
    stream = StreamProcessor(2)
    assert stream.push_bar(bar) is True
    item = stream.drain()[0]
    assert item["type"] == "bar"
    assert item["close"] == "1.00000000000000000002"
    assert item["volume"] == "0.00000000000000000009"


def test_native_bar_validation_rejects_malformed_decimal_text() -> None:
    from autotrader.native import bar_event, validate_bar

    bar = bar_event(
        venue="bybit",
        symbol="BTC/USDT",
        timestamp_ns=1_800_000_000_000_000_000,
        sequence=4,
        open="1.0",
        high="1.1",
        low="0.9",
        close="1.0",
        volume="NaN",
    )
    with pytest.raises((ValueError, RuntimeError), match="decimal strings"):
        validate_bar(bar)


@pytest.mark.parametrize(
    ("open_price", "high_price", "low_price", "close_price"),
    [
        ("101", "100", "99", "100.5"),
        ("100", "101", "99", "102"),
        ("100", "102", "101", "100.5"),
        ("100", "102", "99", "98"),
        (
            "1.00000000000000000002",
            "1.00000000000000000001",
            "1.0",
            "1.00000000000000000000",
        ),
    ],
)
def test_native_bar_validation_rejects_inconsistent_ohlc(
    open_price, high_price, low_price, close_price
):
    from autotrader.native import bar_event, validate_bar

    bar = bar_event(
        venue="bybit",
        symbol="BTC/USDT",
        timestamp_ns=1_800_000_000_000_000_000,
        sequence=5,
        open=open_price,
        high=high_price,
        low=low_price,
        close=close_price,
        volume="1",
    )
    with pytest.raises((ValueError, RuntimeError), match="bar high must be"):
        validate_bar(bar)
