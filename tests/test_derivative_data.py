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


def test_live_perpetual_snapshot_keeps_missing_exchange_fields_null():
    import asyncio

    from autotrader.derivative_data import fetch_okx_market_snapshot

    class Response:
        ok = True

        def __init__(self, data):
            self.data = data

        async def json(self):
            return {"code": "0", "data": self.data}

    instrument = {
        "instId": "BTC-USDT-SWAP",
        "instFamily": "BTC-USDT",
        "uly": "BTC-USDT",
        "state": "live",
    }
    ticker = {
        "instId": "BTC-USDT-SWAP", "last": "65000",
        "bidPx": "64999", "askPx": "65001", "ts": "1800000000000",
    }
    # OKX /market/books rows contain bids/asks/ts but omit instId by design.
    book = {
        "ts": "1800000000000",
        "bids": [["64999", "2"]], "asks": [["65001", "3"]],
    }

    async def fetcher(url, headers):
        if "/public/instruments?" in url:
            data = [instrument]
        elif "/market/ticker?" in url:
            data = [ticker]
        elif "/market/books?" in url:
            data = [book]
        elif "/public/mark-price?" in url:
            data = [{"instId": "BTC-USDT-SWAP", "markPx": "65000"}]
        elif "/market/index-tickers?" in url:
            data = [{"instId": "BTC-USDT", "idxPx": "65000", "ts": "1800000000000"}]
        elif "/public/funding-rate?" in url or "/public/open-interest?" in url:
            data = []
        else:
            raise AssertionError(f"unexpected OKX request: {url}")
        return Response(data)

    result = asyncio.run(fetch_okx_market_snapshot(
        "BTC-USDT-SWAP", "perpetual", fetcher=fetcher
    ))
    assert result["ticker"]["last"] == "65000"
    assert result["order_book"]["bids"]
    assert result["bid_ask_spread"] == "2"
    assert result["funding"] is None
    assert result["open_interest"] is None
    assert result["exchange_timestamps"]["ticker"] == "1800000000000"
    assert result["data_mode"] == "live_public_exchange_api"


def test_live_snapshot_rejects_ticker_for_another_instrument():
    import asyncio

    from autotrader.derivative_data import fetch_okx_market_snapshot

    class Response:
        ok = True

        def __init__(self, data):
            self.data = data

        async def json(self):
            return {"code": "0", "data": self.data}

    async def fetcher(url, headers):
        if "/public/instruments?" in url:
            data = [{"instId": "BTC-USDT-SWAP", "instFamily": "BTC-USDT"}]
        elif "/market/ticker?" in url:
            data = [{"instId": "ETH-USDT-SWAP", "last": "2000"}]
        else:
            data = []
        return Response(data)

    with pytest.raises(RuntimeError, match="ticker instrument"):
        asyncio.run(fetch_okx_market_snapshot(
            "BTC-USDT-SWAP", "perpetual", fetcher=fetcher
        ))


def test_option_snapshot_uses_official_inst_family_parameter_and_exchange_greeks():
    import asyncio

    from autotrader.derivative_data import fetch_okx_market_snapshot

    class Response:
        ok = True

        def __init__(self, data):
            self.data = data

        async def json(self):
            return {"code": "0", "data": self.data}

    inst_id = "BTC-USD-261227-38000-C"
    greeks = {
        "instId": inst_id, "markVol": "0.42", "bidVol": "0.40",
        "askVol": "0.44", "delta": "0.55", "gamma": "0.0002",
        "vega": "0.08", "theta": "-0.03", "ts": "1800000000000",
    }
    requested_summary = False

    async def fetcher(url, headers):
        nonlocal requested_summary
        if "/public/instruments?" in url:
            data = [{
                "instId": inst_id, "instFamily": "BTC-USD",
                "uly": "BTC-USD", "state": "live",
            }]
        elif "/market/ticker?" in url:
            data = [{"instId": inst_id, "last": "0.012", "ts": "1800000000000"}]
        elif "/market/books?" in url:
            data = [{"bids": [["0.011", "1"]], "asks": [["0.013", "1"]], "ts": "1800000000000"}]
        elif "/public/mark-price?" in url:
            data = []
        elif "/market/index-tickers?" in url:
            data = [{"instId": "BTC-USD", "idxPx": "65000", "ts": "1800000000000"}]
        elif "/public/opt-summary?" in url:
            assert "instFamily=BTC-USD" in url
            assert "uly=" not in url
            requested_summary = True
            data = [greeks]
        else:
            raise AssertionError(f"unexpected OKX request: {url}")
        return Response(data)

    result = asyncio.run(fetch_okx_market_snapshot(
        inst_id, "option", fetcher=fetcher
    ))
    assert requested_summary
    assert result["option_greeks"]["markVol"] == "0.42"
    assert result["option_greeks"]["delta"] == "0.55"


def test_option_surface_joins_real_instruments_tickers_and_exchange_iv():
    import asyncio

    from autotrader.derivative_data import fetch_okx_option_surface

    class Response:
        ok = True

        def __init__(self, data):
            self.data = data

        async def json(self):
            return {"code": "0", "data": self.data}

    instruments = [
        {
            "instId": "BTC-USD-261227-38000-C", "instFamily": "BTC-USD",
            "state": "live", "expTime": "1800000000000",
            "stk": "38000", "optType": "C",
        },
        {
            "instId": "BTC-USD-261227-40000-P", "instFamily": "BTC-USD",
            "state": "live", "expTime": "1800000000000",
            "stk": "40000", "optType": "P",
        },
    ]
    summaries = [
        {
            "instId": "BTC-USD-261227-38000-C", "uly": "BTC-USD",
            "markVol": "0.42", "bidVol": "0.40", "askVol": "0.44",
            "delta": "0.55", "gamma": "0.0002", "vega": "0.08",
            "theta": "-0.03", "fwdPx": "65000", "ts": "1800000000000",
        },
        {
            "instId": "BTC-USD-261227-40000-P", "uly": "BTC-USD",
            "markVol": "0.48", "bidVol": "0.46", "askVol": "0.50",
            "delta": "-0.40", "gamma": "0.0003", "vega": "0.07",
            "theta": "-0.02", "fwdPx": "65000", "ts": "1800000000000",
        },
    ]

    async def fetcher(url, headers):
        if "/public/instruments?" in url:
            assert "instFamily=BTC-USD" in url
            data = instruments
        elif "/market/tickers?" in url:
            data = [
                {"instId": row["instId"], "last": "0.01", "ts": "1800000000000"}
                for row in instruments
            ]
        elif "/public/opt-summary?" in url:
            assert "instFamily=BTC-USD" in url
            data = summaries
        else:
            raise AssertionError(f"unexpected OKX request: {url}")
        return Response(data)

    result = asyncio.run(fetch_okx_option_surface("BTC-USD", 20, fetcher=fetcher))
    assert result["data_mode"] == "live_exchange_option_surface"
    assert result["surface_method"] == "exchange_fitted_mark_implied_volatility"
    assert result["interpolation"] is False
    assert result["count"] == 2
    assert result["points"][0]["implied_volatility"] == "0.42"
    assert result["points"][1]["implied_volatility"] == "0.48"
    assert result["points"][0]["delta"] == "0.55"


def test_option_surface_fails_closed_when_exchange_has_no_iv_observations():
    import asyncio

    from autotrader.derivative_data import fetch_okx_option_surface

    class Response:
        ok = True

        def __init__(self, data):
            self.data = data

        async def json(self):
            return {"code": "0", "data": self.data}

    async def fetcher(url, headers):
        if "/public/instruments?" in url:
            data = [{
                "instId": "BTC-USD-261227-38000-C",
                "instFamily": "BTC-USD", "state": "live",
            }]
        elif "/market/tickers?" in url:
            data = [{"instId": "BTC-USD-261227-38000-C", "last": "0.01"}]
        else:
            data = []
        return Response(data)

    with pytest.raises(RuntimeError, match="no fitted option market data"):
        asyncio.run(fetch_okx_option_surface("BTC-USD", 20, fetcher=fetcher))



def test_okx_full_catalogue_discovers_all_families_and_counts_only_live_instruments():
    import asyncio
    from urllib.parse import parse_qs, urlsplit

    from autotrader.derivative_data import fetch_okx_derivatives_catalogue

    class Response:
        ok = True

        def __init__(self, data):
            self.data = data

        async def json(self):
            return {"code": "0", "data": self.data}

    class InvalidFamilyResponse:
        ok = False
        status = 400

        async def text(self):
            return '{"code":"51000","msg":"Parameter instFamily error"}'

    calls = []

    async def fetcher(url, headers):
        calls.append(url)
        parsed = urlsplit(url)
        query = parse_qs(parsed.query)
        if parsed.path.endswith("/public/underlying"):
            inst_type = query["instType"][0]
            families = {
                "FUTURES": [["BTC-USD", "ETH-USD", "0G-USD"]],
                "SWAP": [["BTC-USDT"]],
                "OPTION": [["BTC-USD", "ETH-USD"]],
            }[inst_type]
            return Response(families)
        if parsed.path.endswith("/public/instruments"):
            inst_type = query["instType"][0]
            family_values = query.get("instFamily", [None])[0]
            if family_values == "0G-USD":
                return InvalidFamilyResponse()
            rows = {
                "FUTURES": [
                    {"instId": "BTC-USD-261227", "instFamily": "BTC-USD", "state": "live"},
                    {"instId": "ETH-USD-261227", "instFamily": "ETH-USD", "state": "suspend"},
                ],
                "SWAP": [
                    {"instId": "BTC-USDT-SWAP", "instFamily": "BTC-USDT", "state": "live"},
                ],
                "OPTION": [
                    {"instId": "BTC-USD-261227-50000-C", "instFamily": "BTC-USD", "state": "live"},
                    {"instId": "ETH-USD-261227-3000-C", "instFamily": "ETH-USD", "state": "live"},
                ],
            }[inst_type]
            return Response([
                row for row in rows
                if family_values is None or row["instFamily"] == family_values
            ])
        if parsed.path.endswith("/market/tickers"):
            return Response([
                {"instId": "BTC-USD-261227", "last": "65000"},
                {"instId": "BTC-USDT-SWAP", "last": "65000"},
            ])
        raise AssertionError(f"unexpected OKX request: {url}")

    result = asyncio.run(fetch_okx_derivatives_catalogue(fetcher=fetcher))
    by_kind = {item["kind"]: item for item in result["products"]}
    assert result["data_mode"] == "live_public_exchange_api"
    assert by_kind["future"]["families"] == ["BTC-USD", "ETH-USD"]
    assert by_kind["future"]["families_count"] == 2
    assert by_kind["future"]["discovered_families_count"] == 3
    assert by_kind["future"]["unavailable_families"] == [{
        "family": "0G-USD",
        "reason": "not_available_in_okx_eea_instruments_catalogue",
    }]
    assert by_kind["future"]["total_count"] == 2
    assert by_kind["future"]["live_count"] == 1
    assert by_kind["future"]["non_live_count"] == 1
    assert by_kind["perpetual"]["live_count"] == 1
    assert by_kind["option"]["families_count"] == 2
    assert by_kind["option"]["live_count"] == 2
    assert any("/public/underlying?instType=FUTURES" in call for call in calls)


def test_okx_full_catalogue_rejects_invalid_limit():
    import asyncio
    from autotrader.derivative_data import fetch_okx_derivatives_catalogue

    for value in (0, 2001, True):
        with pytest.raises(ValueError):
            asyncio.run(fetch_okx_derivatives_catalogue(limit=value))
