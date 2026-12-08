"""Serving venue photos and deposit proofs to browsers.

Telegram gives us `file_id`s, which a browser cannot render. This module
resolves a file_id to actual bytes, caching them on disk — file_ids are stable,
so a fetched image never needs re-fetching.

Two guards live here and both matter:

* `is_file_ref_allowed` — without it the endpoint is an open proxy for every
  file the bot can reach.
* `read_local_asset` — seeded venues may reference repo-relative image paths,
  so the resolved path is confined to the assets directory.
"""

from __future__ import annotations

import hashlib
import logging
import mimetypes
from pathlib import Path

from aiogram import Bot
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import Booking, Venue

logger = logging.getLogger(__name__)

ASSETS_ROOT = Path(__file__).resolve().parents[2] / "assets"


class MediaNotFound(Exception):
    """The reference does not resolve to anything we can serve."""


class MediaForbidden(Exception):
    """The reference is real but the caller may not have it."""


async def is_file_ref_allowed(
    session: AsyncSession,
    file_ref: str,
    telegram_id: int,
    is_admin: bool = False,
) -> bool:
    """Whether `telegram_id` may fetch this reference.

    Allowed when it is one of a venue's published photos (public to any
    authenticated client), or the caller's own deposit proof. Admins may also
    fetch any deposit proof.
    """
    venue_photo_blobs = await session.scalars(
        select(Venue.photo_file_ids).where(Venue.photo_file_ids.is_not(None))
    )
    for blob in venue_photo_blobs:
        if file_ref in {ref.strip() for ref in (blob or "").split(",") if ref.strip()}:
            return True

    proof_query = select(Booking.id).where(Booking.deposit_proof_file_id == file_ref)
    if not is_admin:
        proof_query = proof_query.where(Booking.client_telegram_id == telegram_id)
    return await session.scalar(proof_query) is not None


def _looks_like_local_path(file_ref: str) -> bool:
    """Seeded venues may point at repo images rather than Telegram file_ids."""
    return "/" in file_ref or file_ref.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))


def read_local_asset(file_ref: str) -> tuple[bytes, str]:
    """Read a seeded image from disk, refusing anything outside the assets dir."""
    candidate = (ASSETS_ROOT / Path(file_ref).name).resolve()
    # Confine to ASSETS_ROOT: `file_ref` is attacker-influenceable text.
    if not candidate.is_relative_to(ASSETS_ROOT) or not candidate.is_file():
        raise MediaNotFound(f"No local asset for {file_ref!r}.")
    content_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
    return candidate.read_bytes(), content_type


def _cache_path(cache_dir: Path, file_ref: str) -> Path:
    """Hash the reference — file_ids are not safe filesystem names."""
    digest = hashlib.sha256(file_ref.encode()).hexdigest()
    return cache_dir / digest[:2] / digest


async def fetch_media(
    bot: Bot,
    cache_dir: Path,
    file_ref: str,
) -> tuple[bytes, str]:
    """Return (bytes, content_type) for a file reference, caching Telegram fetches."""
    if _looks_like_local_path(file_ref):
        return read_local_asset(file_ref)

    cached = _cache_path(cache_dir, file_ref)
    meta = cached.with_suffix(".type")
    if cached.is_file():
        content_type = meta.read_text().strip() if meta.is_file() else "image/jpeg"
        return cached.read_bytes(), content_type

    try:
        tg_file = await bot.get_file(file_ref)
        buffer = await bot.download_file(tg_file.file_path)
    except Exception as exc:
        logger.warning("Failed to download %s from Telegram: %s", file_ref, exc)
        raise MediaNotFound(f"Telegram has no file for {file_ref!r}.") from exc

    content = buffer.read()
    content_type = mimetypes.guess_type(tg_file.file_path or "")[0] or "image/jpeg"

    try:
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(content)
        meta.write_text(content_type)
    except OSError as exc:
        # A broken cache must not break serving.
        logger.warning("Could not cache %s: %s", file_ref, exc)

    return content, content_type
