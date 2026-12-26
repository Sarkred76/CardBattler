"""Telegram Mini App initData verification (HMAC-SHA256)."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any
from urllib.parse import parse_qsl


class TelegramAuthError(ValueError):
    """Raised when Telegram initData is missing, invalid, or expired."""


def verify_init_data(
    init_data: str,
    bot_token: str,
    *,
    max_age_seconds: int = 86_400,
    now: int | None = None,
) -> dict[str, Any]:
    """Verify raw Telegram.WebApp.initData and return its parsed fields.

    Never trust initDataUnsafe or a user ID supplied separately by the browser.
    The raw initData string must be sent to this function unchanged.
    """
    if not init_data or not bot_token:
        raise TelegramAuthError("Telegram initData or bot token is missing.")

    try:
        pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
    except ValueError as exc:
        raise TelegramAuthError("Malformed Telegram initData.") from exc

    # Reject duplicate fields so there is no ambiguity about which value is signed.
    fields: dict[str, str] = {}
    for key, value in pairs:
        if key in fields:
            raise TelegramAuthError("Duplicate fields in Telegram initData.")
        fields[key] = value

    received_hash = fields.pop("hash", None)
    if not received_hash:
        raise TelegramAuthError("Telegram signature is missing.")

    data_check_string = "\n".join(
        f"{key}={value}" for key, value in sorted(fields.items())
    )

    # Telegram's documented two-step HMAC-SHA256 verification.
    secret_key = hmac.new(
        key=b"WebAppData",
        msg=bot_token.encode("utf-8"),
        digestmod=hashlib.sha256,
    ).digest()
    calculated_hash = hmac.new(
        key=secret_key,
        msg=data_check_string.encode("utf-8"),
        digestmod=hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(calculated_hash, received_hash):
        raise TelegramAuthError("Invalid Telegram signature.")

    try:
        auth_date = int(fields["auth_date"])
    except (KeyError, TypeError, ValueError) as exc:
        raise TelegramAuthError("Telegram auth_date is missing or invalid.") from exc

    current_time = int(time.time()) if now is None else int(now)
    if auth_date > current_time + 30:
        raise TelegramAuthError("Telegram auth_date is in the future.")
    if current_time - auth_date > max_age_seconds:
        raise TelegramAuthError("Telegram initData has expired. Reopen the Mini App.")

    try:
        user = json.loads(fields["user"])
    except (KeyError, json.JSONDecodeError) as exc:
        raise TelegramAuthError("Telegram user data is missing or invalid.") from exc

    if not isinstance(user, dict) or not user.get("id"):
        raise TelegramAuthError("Telegram user ID is missing.")

    fields["user"] = user
    fields["auth_date"] = auth_date
    return fields
