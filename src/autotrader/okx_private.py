"""Authenticated, read-only OKX EEA account access.

This adapter can only read balances, account configuration, positions and
pending orders. It deliberately contains no order, transfer, withdrawal or
account-setting methods.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
from datetime import datetime, timezone
from urllib.parse import urlencode


BASE_URL = "https://eea.okx.com"


def _credentials(env) -> tuple[str, str, str]:
    values = (
        getattr(env, "OKX_API_KEY", None),
        getattr(env, "OKX_API_SECRET", None),
        getattr(env, "OKX_API_PASSPHRASE", None),
    )
    if any(not isinstance(value, str) or not value.strip() for value in values):
        raise RuntimeError("okx_api_credentials_not_configured")
    return tuple(value.strip() for value in values)


def create_signature(
    timestamp: str, method: str, request_path: str, body: str, secret: str
) -> str:
    """Return OKX's Base64-encoded HMAC-SHA256 request signature."""
    prehash = timestamp + method.upper() + request_path + body
    digest = hmac.new(
        secret.encode("utf-8"), prehash.encode("utf-8"), hashlib.sha256
    ).digest()
    return base64.b64encode(digest).decode("ascii")


def _native(value):
    if hasattr(value, "to_py"):
        return value.to_py()
    return value


async def _get_private_json(env, path: str, params: dict | None = None, *, fetcher=None) -> dict:
    key, secret, passphrase = _credentials(env)
    if fetcher is None:
        from pyodide.http import pyfetch
        fetcher = pyfetch

    query = urlencode(params or {})
    request_path = path + ("?" + query if query else "")
    timestamp = (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )
    signature = create_signature(timestamp, "GET", request_path, "", secret)
    headers = {
        "Accept": "application/json",
        "OK-ACCESS-KEY": key,
        "OK-ACCESS-SIGN": signature,
        "OK-ACCESS-TIMESTAMP": timestamp,
        "OK-ACCESS-PASSPHRASE": passphrase,
    }
    response = await fetcher(BASE_URL + request_path, headers=headers)
    if not response.ok:
        raise RuntimeError(f"okx_private_api_http_{response.status}")
    payload = _native(await response.json())
    if not isinstance(payload, dict) or payload.get("code") != "0":
        code = payload.get("code", "invalid_response") if isinstance(payload, dict) else "invalid_response"
        message = payload.get("msg", "unknown_error") if isinstance(payload, dict) else "invalid_response"
        raise RuntimeError(f"okx_private_api_error_{code}:{str(message)[:160]}")
    return payload


async def fetch_okx_account_snapshot(env, *, fetcher=None) -> dict:
    """Read actual OKX account state; fail closed if credentials or API fail."""
    balance = await _get_private_json(
        env, "/api/v5/account/balance", fetcher=fetcher
    )
    config = await _get_private_json(
        env, "/api/v5/account/config", fetcher=fetcher
    )
    positions = await _get_private_json(
        env, "/api/v5/account/positions", {"limit": "100"}, fetcher=fetcher
    )
    pending = await _get_private_json(
        env, "/api/v5/trade/orders-pending", {"limit": "100"}, fetcher=fetcher
    )
    return {
        "exchange": "okx",
        "account": config.get("data", []),
        "balances": balance.get("data", []),
        "positions": positions.get("data", []),
        "pending_orders": pending.get("data", []),
        "data_timestamp": datetime.now(timezone.utc).isoformat(),
        "data_mode": "live_authenticated_exchange_api",
        "permissions_required": "read_only",
        "order_execution": "not_implemented",
    }
