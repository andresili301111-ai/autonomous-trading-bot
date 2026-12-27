from __future__ import annotations

import json
from decimal import Decimal
from unittest.mock import patch
from urllib.error import HTTPError

import scripts.run_intraday_backtest as runner


def test_binance_spot_instrument_filters_are_parsed() -> None:
    payload = {
        "symbols": [
            {
                "symbol": "BTCUSDT",
                "status": "TRADING",
                "filters": [
                    {"filterType": "PRICE_FILTER", "tickSize": "0.10"},
                    {"filterType": "LOT_SIZE", "stepSize": "0.00001", "minQty": "0.00001"},
                    {"filterType": "MIN_NOTIONAL", "minNotional": "5"},
                ],
            }
        ]
    }
    with patch.object(runner, "binance_request_json", return_value=payload):
        filters = runner.fetch_binance_instrument("BTCUSDT")

    assert filters == (
        Decimal("0.10"),
        Decimal("0.00001"),
        Decimal("0.00001"),
        Decimal(5),
    )


def test_binance_klines_are_converted_to_close_timestamp_bars() -> None:
    start_ms = 1_800_000_000_000
    interval_ms = runner.INTERVAL_MS["15"]
    rows = [
        [
            str(start_ms),
            "100",
            "102",
            "99",
            "101",
            "12.5",
            str(start_ms + interval_ms - 1),
            "1250",
            "20",
            "6",
            "600",
            "0",
        ],
        [
            str(start_ms + interval_ms),
            "101",
            "103",
            "100",
            "102",
            "10.0",
            str(start_ms + 2 * interval_ms - 1),
            "1020",
            "18",
            "5",
            "510",
            "0",
        ],
    ]
    with (
        patch.object(runner, "binance_request_json", return_value=rows),
        patch.object(runner.time, "sleep"),
    ):
        bars = runner.fetch_binance_klines(
            "BTCUSDT",
            "15",
            start_ms,
            start_ms + 2 * interval_ms,
            now_ms=start_ms + 2 * interval_ms,
        )

    assert len(bars) == 2
    assert bars[0].close == Decimal(101)
    assert bars[0].volume == Decimal("12.5")
    assert round(bars[0].timestamp.timestamp() * 1000) == start_ms + interval_ms - 1
    runner.validate_contiguous(bars, "15")


def test_binance_public_api_tries_next_host_after_http_403() -> None:
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self):
            return json.dumps({"serverTime": 123}).encode("utf-8")

    first_error = HTTPError("https://first.example", 403, "forbidden", None, None)
    with (
        patch.object(runner, "BINANCE_API_BASES", ("https://first.example", "https://second.example")),
        patch.object(runner, "BINANCE_API_BASE_USED", None),
        patch.object(runner, "urlopen", side_effect=[first_error, FakeResponse()]),
        patch.dict("os.environ", {"BINANCE_API_BASE": ""}),
    ):
        payload = runner.binance_request_json("/api/v3/time", {})
        assert runner.BINANCE_API_BASE_USED == "https://second.example"

    assert payload == {"serverTime": 123}
