import hashlib
import hmac
import json
from urllib.parse import urlencode

import pytest

from autotrader.telegram_auth import validate_init_data


def signed_init_data(token="bot:secret", user_id=424242, auth_date=1_800_000_000):
    fields = {
        "auth_date": str(auth_date),
        "user": json.dumps({"id": user_id, "first_name": "Owner"}, separators=(",", ":")),
    }
    check = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


def test_valid_signed_init_data_accepts_only_configured_owner():
    result = validate_init_data(
        signed_init_data(), "bot:secret", "424242", now=1_800_000_030
    )
    assert result["id"] == "424242"
    assert result["first_name"] == "Owner"


def test_signed_init_data_rejects_another_telegram_account():
    with pytest.raises(PermissionError, match="not authorized"):
        validate_init_data(
            signed_init_data(user_id=7), "bot:secret", "424242", now=1_800_000_030
        )


def test_signed_init_data_rejects_tampering():
    data = signed_init_data().replace("Owner", "Intruder")
    with pytest.raises(PermissionError, match="signature"):
        validate_init_data(data, "bot:secret", "424242", now=1_800_000_030)


def test_signed_init_data_rejects_expired_authentication():
    with pytest.raises(PermissionError, match="expired"):
        validate_init_data(
            signed_init_data(auth_date=1_799_000_000),
            "bot:secret",
            "424242",
            now=1_800_000_000,
        )


def test_signed_init_data_fails_closed_without_owner_configuration():
    with pytest.raises(PermissionError, match="not configured"):
        validate_init_data(signed_init_data(), "bot:secret", "", now=1_800_000_030)
