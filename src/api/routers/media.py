from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response, status

from src.api.deps import SessionDep, SettingsDep, UserDep
from src.api.services import notify
from src.api.services.media_cache import (
    MediaNotFound,
    fetch_media,
    is_file_ref_allowed,
)

router = APIRouter()


@router.get("/media/{file_ref:path}")
async def get_media(
    file_ref: str,
    session: SessionDep,
    user: UserDep,
    settings: SettingsDep,
) -> Response:
    """Serve a venue photo or the caller's own deposit proof.

    Authorisation happens before any fetch: without it this endpoint would
    proxy arbitrary files out of the bot's storage to anyone with a valid
    Telegram session.
    """
    if not file_ref:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")

    allowed = await is_file_ref_allowed(
        session=session,
        file_ref=file_ref,
        telegram_id=user.telegram_id,
    )
    if not allowed:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not allowed.")

    try:
        content, content_type = await fetch_media(
            bot=notify.get_bot(),
            cache_dir=settings.media_cache_dir,
            file_ref=file_ref,
        )
    except MediaNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.") from exc

    return Response(
        content=content,
        media_type=content_type,
        # file_ids are stable, so this can be cached hard.
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )
