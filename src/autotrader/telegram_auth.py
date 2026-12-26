"""Telegram Mini App authentication with owner-only authorization."""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl


def validate_init_data(
    init_data: str,
    bot_token: str,
    allowed_user_id: str,
    *,
    now: int | None = None,
    max_age_seconds: int = 3600,
) -> dict:
    if not init_data or not bot_token or not allowed_user_id:
        raise PermissionError("Telegram owner authentication is not configured")
    try:
        pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
    except ValueError as error:
        raise PermissionError("Telegram initData format is invalid") from error
    if len({key for key, _ in pairs}) != len(pairs):
        raise PermissionError("Telegram initData contains duplicate fields")
    values = dict(pairs)
    supplied_hash = values.pop("hash", "")
    if not supplied_hash:
        raise PermissionError("Telegram initData signature is missing")
    check_string = "\n".join(f"{key}={value}" for key, value in sorted(values.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    expected_hash = hmac.new(secret_key, check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected_hash, supplied_hash):
        raise PermissionError("Telegram initData signature is invalid")
    try:
        auth_date = int(values["auth_date"])
        user = json.loads(values["user"])
        user_id = str(int(user["id"]))
    except (KeyError, ValueError, TypeError, json.JSONDecodeError) as error:
        raise PermissionError("Telegram initData user or auth_date is invalid") from error
    if isinstance(max_age_seconds, bool) or not isinstance(max_age_seconds, int) or max_age_seconds < 1:
        raise ValueError("max_age_seconds must be a positive integer")
    current_time = int(time.time()) if now is None else int(now)
    age = current_time - auth_date
    if age < -60 or age > max_age_seconds:
        raise PermissionError("Telegram initData has expired")
    if not hmac.compare_digest(user_id, str(allowed_user_id)):
        raise PermissionError("This Telegram account is not authorized")
    return {"id": user_id, "first_name": str(user.get("first_name", "")), "auth_date": auth_date}

def is_owner_private_message(message: object, allowed_user_id: str) -> bool:
    """Accept only a direct private chat whose sender and chat are the owner."""
    if not isinstance(message, dict) or not allowed_user_id:
        return False
    sender = message.get("from")
    chat = message.get("chat")
    if not isinstance(sender, dict) or not isinstance(chat, dict):
        return False
    if chat.get("type") != "private":
        return False
    sender_id = str(sender.get("id", ""))
    chat_id = str(chat.get("id", ""))
    owner_id = str(allowed_user_id)
    return (
        bool(sender_id)
        and bool(chat_id)
        and hmac.compare_digest(sender_id, owner_id)
        and hmac.compare_digest(chat_id, owner_id)
    )

