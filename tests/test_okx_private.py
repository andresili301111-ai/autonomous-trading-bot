import asyncio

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
