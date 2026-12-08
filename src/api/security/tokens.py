"""Admin dashboard session tokens.

Only the admin website uses these. Mini App clients re-present their signed
`initData` on every request instead, so they need no server-issued token.
"""

from __future__ import annotations

import datetime

import jwt

from src.db.enums import AdminRole


class TokenError(Exception):
    """Raised when an admin session token is missing, malformed or expired."""


def issue_admin_token(
    telegram_id: int,
    role: str,
    secret: str,
    ttl_seconds: int,
    algorithm: str = "HS256",
) -> tuple[str, int]:
    """Issue an admin session token. Returns (token, expires_in_seconds)."""
    now = datetime.datetime.now(datetime.timezone.utc)
    expires_at = now + datetime.timedelta(seconds=ttl_seconds)
    payload = {
        "sub": str(telegram_id),
        "role": str(role),
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    return jwt.encode(payload, secret, algorithm=algorithm), ttl_seconds


def decode_admin_token(
    token: str,
    secret: str,
    algorithm: str = "HS256",
) -> tuple[int, str]:
    """Decode an admin session token. Returns (telegram_id, role).

    The role here is only a hint carried from login time — every request still
    re-checks the `admins` table, so revoking an admin takes effect immediately
    rather than when their token happens to expire.
    """
    if not token:
        raise TokenError("Token is missing.")

    try:
        payload = jwt.decode(token, secret, algorithms=[algorithm])
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("Session has expired.") from exc
    except jwt.PyJWTError as exc:
        raise TokenError("Session token is invalid.") from exc

    try:
        telegram_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError) as exc:
        raise TokenError("Session token has no valid subject.") from exc

    return telegram_id, str(payload.get("role") or AdminRole.VIEWER)
