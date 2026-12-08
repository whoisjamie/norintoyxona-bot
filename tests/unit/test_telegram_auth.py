"""Security tests for Telegram payload validation.

These guard the only thing standing between the API and anyone being able to
act as any user, so they are deliberately blunt: forge it, age it, swap the
algorithm, and assert every one of those is rejected.
"""

import datetime
import hashlib
import hmac
import json
from operator import itemgetter
from urllib.parse import urlencode

import pytest

from src.api.security.telegram_auth import (
    TelegramAuthError,
    verify_init_data,
    verify_login_widget,
)
from src.api.security.tokens import TokenError, decode_admin_token, issue_admin_token

BOT_TOKEN = "123456:TEST-TOKEN-FOR-UNIT-TESTS"
MAX_AGE = 86400
# 32+ bytes, matching what production must use (openssl rand -hex 32)
TEST_SECRET = "0123456789abcdef0123456789abcdef0123456789abcdef"
OTHER_SECRET = "fedcba9876543210fedcba9876543210fedcba9876543210"


def _now_ts() -> int:
    return int(datetime.datetime.now(datetime.timezone.utc).timestamp())


def build_init_data(
    telegram_id: int = 555001,
    auth_date: int | None = None,
    token: str = BOT_TOKEN,
    **extra,
) -> str:
    """Build a correctly signed Mini App initData string."""
    fields = {
        "auth_date": str(auth_date if auth_date is not None else _now_ts()),
        "query_id": "AAF-test",
        "user": json.dumps(
            {
                "id": telegram_id,
                "first_name": "Dilnoza",
                "last_name": "Rasulova",
                "username": "dilnoza",
                "language_code": "uz",
            },
            separators=(",", ":"),
        ),
        **extra,
    }
    data_check_string = "\n".join(
        f"{k}={v}" for k, v in sorted(fields.items(), key=itemgetter(0))
    )
    secret_key = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(
        secret_key, data_check_string.encode(), hashlib.sha256
    ).hexdigest()
    return urlencode(fields)


def build_login_payload(
    telegram_id: int = 777002,
    auth_date: int | None = None,
    token: str = BOT_TOKEN,
) -> dict:
    """Build a correctly signed Telegram Login Widget payload."""
    fields = {
        "id": str(telegram_id),
        "first_name": "Jamshid",
        "username": "jamshid",
        "auth_date": str(auth_date if auth_date is not None else _now_ts()),
    }
    data_check_string = "\n".join(
        f"{k}={v}" for k, v in sorted(fields.items(), key=itemgetter(0))
    )
    secret_key = hashlib.sha256(token.encode()).digest()
    fields["hash"] = hmac.new(
        secret_key, data_check_string.encode(), hashlib.sha256
    ).hexdigest()
    return fields


# --------------------------------------------------------------------------
# Mini App initData
# --------------------------------------------------------------------------

def test_valid_init_data_yields_identity():
    identity = verify_init_data(build_init_data(), BOT_TOKEN, MAX_AGE)

    assert identity.telegram_id == 555001
    assert identity.full_name == "Dilnoza Rasulova"
    assert identity.language_code == "uz"


def test_tampered_hash_is_rejected():
    init_data = build_init_data()
    tampered = init_data.replace("hash=", "hash=0")[:-1]

    with pytest.raises(TelegramAuthError):
        verify_init_data(tampered, BOT_TOKEN, MAX_AGE)


def test_swapping_the_user_without_resigning_is_rejected():
    """The attack that matters: keep a valid hash, change who you claim to be."""
    original = build_init_data(telegram_id=555001)
    attacker = original.replace("555001", "999999")

    with pytest.raises(TelegramAuthError):
        verify_init_data(attacker, BOT_TOKEN, MAX_AGE)


def test_init_data_signed_with_another_bot_token_is_rejected():
    foreign = build_init_data(token="999999:SOMEONE-ELSES-BOT-TOKEN")

    with pytest.raises(TelegramAuthError):
        verify_init_data(foreign, BOT_TOKEN, MAX_AGE)


def test_stale_init_data_is_rejected():
    old = build_init_data(auth_date=_now_ts() - (MAX_AGE + 60))

    with pytest.raises(TelegramAuthError, match="expired"):
        verify_init_data(old, BOT_TOKEN, MAX_AGE)


def test_init_data_from_the_future_is_rejected():
    future = build_init_data(auth_date=_now_ts() + 3600)

    with pytest.raises(TelegramAuthError, match="future"):
        verify_init_data(future, BOT_TOKEN, MAX_AGE)


@pytest.mark.parametrize("bad", ["", "not-a-query-string", "auth_date=1&user=%7B%7D"])
def test_missing_or_malformed_init_data_is_rejected(bad):
    with pytest.raises(TelegramAuthError):
        verify_init_data(bad, BOT_TOKEN, MAX_AGE)


# --------------------------------------------------------------------------
# Login Widget
# --------------------------------------------------------------------------

def test_valid_login_widget_payload_yields_identity():
    identity = verify_login_widget(build_login_payload(), BOT_TOKEN, MAX_AGE)

    assert identity.telegram_id == 777002
    assert identity.username == "jamshid"


def test_login_widget_tampered_id_is_rejected():
    payload = build_login_payload(telegram_id=777002)
    payload["id"] = "777003"

    with pytest.raises(TelegramAuthError):
        verify_login_widget(payload, BOT_TOKEN, MAX_AGE)


def test_login_widget_stale_payload_is_rejected():
    payload = build_login_payload(auth_date=_now_ts() - (MAX_AGE + 60))

    with pytest.raises(TelegramAuthError, match="expired"):
        verify_login_widget(payload, BOT_TOKEN, MAX_AGE)


def test_login_widget_missing_hash_is_rejected():
    payload = build_login_payload()
    payload.pop("hash")

    with pytest.raises(TelegramAuthError):
        verify_login_widget(payload, BOT_TOKEN, MAX_AGE)


def test_the_two_schemes_do_not_accept_each_others_signatures():
    """A Login Widget hash must not validate as initData, or vice versa.

    The two use different secrets; mixing them up would be an easy bug with a
    severe consequence, so it is pinned here.
    """
    login_payload = build_login_payload(telegram_id=42)
    # Re-sign initData using the *Login Widget* secret and check it fails.
    fields = {"auth_date": str(_now_ts()), "user": json.dumps({"id": 42})}
    dcs = "\n".join(f"{k}={v}" for k, v in sorted(fields.items(), key=itemgetter(0)))
    wrong_secret = hashlib.sha256(BOT_TOKEN.encode()).digest()
    fields["hash"] = hmac.new(wrong_secret, dcs.encode(), hashlib.sha256).hexdigest()

    with pytest.raises(TelegramAuthError):
        verify_init_data(urlencode(fields), BOT_TOKEN, MAX_AGE)

    # And an initData-style HMAC must not validate as a Login Widget payload.
    init_style = dict(login_payload)
    dcs2 = "\n".join(
        f"{k}={v}" for k, v in sorted(
            {k: v for k, v in init_style.items() if k != "hash"}.items(),
            key=itemgetter(0),
        )
    )
    init_secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    init_style["hash"] = hmac.new(init_secret, dcs2.encode(), hashlib.sha256).hexdigest()

    with pytest.raises(TelegramAuthError):
        verify_login_widget(init_style, BOT_TOKEN, MAX_AGE)


# --------------------------------------------------------------------------
# Admin session tokens
# --------------------------------------------------------------------------

def test_admin_token_roundtrip():
    token, ttl = issue_admin_token(555, "owner", secret=TEST_SECRET, ttl_seconds=3600)
    telegram_id, role = decode_admin_token(token, secret=TEST_SECRET)

    assert (telegram_id, role, ttl) == (555, "owner", 3600)


def test_admin_token_signed_with_another_secret_is_rejected():
    token, _ = issue_admin_token(555, "owner", secret=TEST_SECRET, ttl_seconds=3600)

    with pytest.raises(TokenError):
        decode_admin_token(token, secret=OTHER_SECRET)


def test_expired_admin_token_is_rejected():
    token, _ = issue_admin_token(555, "owner", secret=TEST_SECRET, ttl_seconds=-10)

    with pytest.raises(TokenError, match="expired"):
        decode_admin_token(token, secret=TEST_SECRET)
