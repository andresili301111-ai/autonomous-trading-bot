import pytest

from autotrader.okx_private import _credentials, create_signature


def test_okx_signature_matches_hmac_sha256_reference_vector():
    assert create_signature(
        "2026-01-01T00:00:00.000Z",
        "GET",
        "/api/v5/account/balance",
        "",
        "test-secret",
    ) == "qBkeiZJMgNXh3uuH2hnMO3K171nVvIz4R+enCDNli6o="


def test_private_adapter_fails_closed_without_all_credentials():
    class EmptyEnv:
        OKX_API_KEY = "key"
        OKX_API_SECRET = None
        OKX_API_PASSPHRASE = "passphrase"

    with pytest.raises(RuntimeError, match="not_configured"):
        _credentials(EmptyEnv())


def test_private_adapter_requires_non_empty_credentials():
    class EmptyEnv:
        OKX_API_KEY = " "
        OKX_API_SECRET = "secret"
        OKX_API_PASSPHRASE = "passphrase"

    with pytest.raises(RuntimeError, match="not_configured"):
        _credentials(EmptyEnv())


def test_okx_account_snapshot_reads_only_real_private_endpoints():
    import asyncio
    from urllib.parse import urlsplit

    from autotrader.okx_private import fetch_okx_account_snapshot

    class Env:
        OKX_API_KEY = "key"
        OKX_API_SECRET = "secret"
        OKX_API_PASSPHRASE = "passphrase"

    class Response:
        ok = True

        def __init__(self, data):
            self.data = data

        async def json(self):
            return {"code": "0", "data": self.data}

    calls = []

    async def fetcher(url, headers):
        calls.append((url, headers))
        path = urlsplit(url).path
        payloads = {
            "/api/v5/account/balance": [{"totalEq": "100"}],
            "/api/v5/account/config": [{"acctLv": "1"}],
            "/api/v5/account/positions": [{"instId": "BTC-USDT-SWAP", "pos": "0"}],
            "/api/v5/trade/orders-pending": [],
        }
        return Response(payloads[path])

    snapshot = asyncio.run(fetch_okx_account_snapshot(Env(), fetcher=fetcher))
    assert snapshot["data_mode"] == "live_authenticated_exchange_api"
    assert snapshot["balances"][0]["totalEq"] == "100"
    assert snapshot["positions"][0]["instId"] == "BTC-USDT-SWAP"
    assert snapshot["pending_orders"] == []
    assert snapshot["order_execution"] == "not_implemented"
    assert len(calls) == 4
    assert all(call[1]["OK-ACCESS-KEY"] == "key" for call in calls)
    assert all("OK-ACCESS-SIGN" in call[1] for call in calls)
    assert all(urlsplit(url).path.startswith("/api/v5/account/") or
               urlsplit(url).path == "/api/v5/trade/orders-pending" for url, _ in calls)
