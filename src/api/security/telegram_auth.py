"""Validation of the two different Telegram-signed payloads this API accepts.

They use *different* algorithms and must not be mixed up:

* Mini App `initData`  — secret = HMAC_SHA256(key="WebAppData", msg=bot_token)
* Login Widget payload — secret = SHA256(bot_token)

Both carry the telegram user id. That id is the only trusted source of identity
in the whole API: no endpoint may ever take a telegram id from a request body.
"""

from __future__ import annotations

import dataclasses
import datetime
import hashlib
import hmac
from operator import itemgetter
from typing import Any, Mapping

from aiogram.utils.web_app import safe_parse_webapp_init_data


class TelegramAuthError(Exception):
    """Raised when a Telegram-signed payload is missing, forged or stale."""


@dataclasses.dataclass(frozen=True)
class TelegramIdentity:
    """A verified Telegram user."""

    telegram_id: int
    first_name: str | None = None
    last_name: str | None = None
    username: str | None = None
    language_code: str | None = None

    @property
    def full_name(self) -> str:
        parts = [p for p in (self.first_name, self.last_name) if p]
        return " ".join(parts) or (self.username or str(self.telegram_id))


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _ensure_fresh(auth_date: datetime.datetime | None, max_age_seconds: int) -> None:
    if auth_date is None:
        raise TelegramAuthError("auth_date is missing.")

    if auth_date.tzinfo is None:
        auth_date = auth_date.replace(tzinfo=datetime.timezone.utc)

    age = (_now() - auth_date).total_seconds()
    if age > max_age_seconds:
        raise TelegramAuthError("Authentication data has expired.")
    # A timestamp meaningfully in the future means a forged or skewed payload.
    if age < -300:
        raise TelegramAuthError("auth_date is in the future.")


def verify_init_data(
    init_data: str,
    bot_token: str,
    max_age_seconds: int,
) -> TelegramIdentity:
    """Verify a Mini App `initData` string and return the user it identifies.

    Signature checking is delegated to aiogram's `safe_parse_webapp_init_data`,
    which implements the documented HMAC scheme with `hmac.compare_digest`.
    """
    if not init_data:
        raise TelegramAuthError("initData is missing.")

    try:
        parsed = safe_parse_webapp_init_data(token=bot_token, init_data=init_data)
    except ValueError as exc:
        raise TelegramAuthError("initData signature is invalid.") from exc

    _ensure_fresh(parsed.auth_date, max_age_seconds)

    if parsed.user is None:
        raise TelegramAuthError("initData does not identify a user.")

    return TelegramIdentity(
        telegram_id=parsed.user.id,
        first_name=parsed.user.first_name,
        last_name=parsed.user.last_name,
        username=parsed.user.username,
        language_code=parsed.user.language_code,
    )


def verify_login_widget(
    payload: Mapping[str, Any],
    bot_token: str,
    max_age_seconds: int,
) -> TelegramIdentity:
    """Verify a Telegram Login Widget payload (used by the admin website).

    Note the secret differs from the Mini App scheme: here it is a plain
    SHA256 of the bot token, not an HMAC keyed with "WebAppData".
    """
    data = {k: v for k, v in payload.items() if v is not None}
    received_hash = data.pop("hash", None)
    if not received_hash:
        raise TelegramAuthError("Login payload is missing its hash.")

    data_check_string = "\n".join(
        f"{key}={value}" for key, value in sorted(data.items(), key=itemgetter(0))
    )
    secret_key = hashlib.sha256(bot_token.encode()).digest()
    calculated_hash = hmac.new(
        key=secret_key,
        msg=data_check_string.encode(),
        digestmod=hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(calculated_hash, str(received_hash)):
        raise TelegramAuthError("Login payload signature is invalid.")

    raw_auth_date = data.get("auth_date")
    if raw_auth_date is None:
        raise TelegramAuthError("auth_date is missing.")
    try:
        auth_date = datetime.datetime.fromtimestamp(
            int(raw_auth_date), tz=datetime.timezone.utc
        )
    except (TypeError, ValueError) as exc:
        raise TelegramAuthError("auth_date is not a valid timestamp.") from exc

    _ensure_fresh(auth_date, max_age_seconds)

    try:
        telegram_id = int(data["id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise TelegramAuthError("Login payload does not identify a user.") from exc

    return TelegramIdentity(
        telegram_id=telegram_id,
        first_name=data.get("first_name"),
        last_name=data.get("last_name"),
        username=data.get("username"),
    )
