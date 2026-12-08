from __future__ import annotations

from typing import Annotated, AsyncIterator

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.config import ApiSettings, get_settings
from src.api.security.telegram_auth import (
    TelegramAuthError,
    TelegramIdentity,
    verify_init_data,
)
from src.api.security.tokens import TokenError, decode_admin_token
from src.db.database import async_session_maker
from src.db.enums import AdminRole
from src.db.models import Admin, User
from src.repositories.user import UserRepository


async def get_session() -> AsyncIterator[AsyncSession]:
    async with async_session_maker() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]
SettingsDep = Annotated[ApiSettings, Depends(get_settings)]


# ---------------------------------------------------------------------------
# Mini App clients
# ---------------------------------------------------------------------------

def _extract_init_data(authorization: str | None) -> str:
    """Pull the raw initData out of an `Authorization: tma <initData>` header."""
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization header is missing.",
        )
    scheme, _, value = authorization.partition(" ")
    if scheme.lower() != "tma" or not value:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Expected 'Authorization: tma <initData>'.",
        )
    return value


async def current_identity(
    settings: SettingsDep,
    authorization: Annotated[str | None, Header()] = None,
) -> TelegramIdentity:
    """The verified Telegram user behind this request.

    This is the ONLY trusted source of a client's telegram id.
    """
    init_data = _extract_init_data(authorization)
    try:
        return verify_init_data(
            init_data=init_data,
            bot_token=settings.bot_token,
            max_age_seconds=settings.init_data_max_age_seconds,
        )
    except TelegramAuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)
        ) from exc


IdentityDep = Annotated[TelegramIdentity, Depends(current_identity)]


async def current_user(identity: IdentityDep, session: SessionDep) -> User:
    """Verified identity, upserted into `users`.

    Mirrors what /start does in the bot so a client who only ever uses the Mini
    App still gets a profile row.
    """
    repo = UserRepository(session)
    user = await repo.create_or_update(
        telegram_id=identity.telegram_id,
        full_name=identity.full_name,
    )
    if identity.language_code and not user.language:
        user.language = identity.language_code
    await session.commit()
    await session.refresh(user)
    return user


UserDep = Annotated[User, Depends(current_user)]


# ---------------------------------------------------------------------------
# Admin dashboard
# ---------------------------------------------------------------------------

async def current_admin(
    settings: SettingsDep,
    session: SessionDep,
    authorization: Annotated[str | None, Header()] = None,
) -> Admin:
    """The authenticated admin behind this request.

    The role is re-read from the database on every request rather than trusted
    from the token, so removing an admin takes effect immediately.
    """
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization header is missing.",
        )
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Expected 'Authorization: Bearer <token>'.",
        )

    try:
        telegram_id, _role_hint = decode_admin_token(
            token, secret=settings.jwt_secret, algorithm=settings.jwt_algorithm
        )
    except TokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)
        ) from exc

    admin = await session.scalar(select(Admin).where(Admin.user_id == telegram_id))
    if admin is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is no longer an administrator.",
        )
    return admin


AdminDep = Annotated[Admin, Depends(current_admin)]


async def current_owner(admin: AdminDep) -> Admin:
    """Owner-only gate, mirroring `IsAdmin(AdminRole.OWNER)` in the bot."""
    if str(admin.role) != AdminRole.OWNER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This action is restricted to the owner.",
        )
    return admin


OwnerDep = Annotated[Admin, Depends(current_owner)]
