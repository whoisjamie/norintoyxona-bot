"""Telegram notifications triggered by API actions.

The API owns its own `Bot` instance purely for sending. That is safe alongside
the bot container: only `getUpdates` is exclusive, and the API never polls.

Every notification here reuses the message builders in
`src/services/notifications.py`, so a booking made in the Mini App produces
exactly the same admin message as one made in chat.
"""

from __future__ import annotations

import logging
from functools import lru_cache

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from src.api.config import get_settings
from src.db.database import async_session_maker
from src.db.models import Booking
from src.services.notifications import (
    format_date_uz_notification,
    notify_admins_cancellation_requested,
    notify_admins_deposit_submitted,
    notify_client_of_status_change,
    notify_owners_new_booking,
    send_booking_receipt_pdf,
)

logger = logging.getLogger(__name__)


@lru_cache
def get_bot() -> Bot:
    """A send-only Bot for the API process. Cached for the process lifetime."""
    settings = get_settings()
    return Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode="HTML"),
    )


async def close_bot() -> None:
    bot = get_bot()
    await bot.session.close()


async def _safe(coro_name: str, coro) -> None:
    """Run a notification, swallowing failures.

    A booking is already committed by the time we notify; letting a Telegram
    hiccup surface here would report failure for work that actually succeeded.
    """
    try:
        await coro
    except Exception:
        logger.exception("Notification %s failed", coro_name)


async def announce_new_booking(booking_id: int) -> None:
    await _safe(
        "notify_owners_new_booking",
        notify_owners_new_booking(get_bot(), async_session_maker, booking_id),
    )


async def announce_deposit_submitted(booking_id: int) -> None:
    await _safe(
        "notify_admins_deposit_submitted",
        notify_admins_deposit_submitted(get_bot(), async_session_maker, booking_id),
    )


async def announce_cancellation_requested(booking_id: int) -> None:
    await _safe(
        "notify_admins_cancellation_requested",
        notify_admins_cancellation_requested(get_bot(), async_session_maker, booking_id),
    )


# ---------------------------------------------------------------------------
# Admin-initiated changes — messages sent to the client
# ---------------------------------------------------------------------------

async def _with_booking(booking_id: int, action) -> None:
    """Load a booking with its relations, then run `action(bot, booking)`."""
    async with async_session_maker() as session:
        booking = await session.scalar(
            select(Booking)
            .where(Booking.id == booking_id)
            .options(selectinload(Booking.venue), selectinload(Booking.event_type))
        )
        if not booking:
            logger.warning("Booking %s vanished before notifying", booking_id)
            return
        await action(get_bot(), booking)


async def announce_status_change(booking_id: int, with_pdf: bool = False) -> None:
    """Tell the client their booking status changed.

    Uses the same builder as the bot handlers, so an approval made in the web
    panel produces a message identical to one made from the inline buttons.
    """

    async def action(bot, booking):
        await notify_client_of_status_change(bot, booking)
        if with_pdf:
            await send_booking_receipt_pdf(bot, booking)

    await _safe("announce_status_change", _with_booking(booking_id, action))


async def announce_deposit_rejected(booking_id: int) -> None:
    async def action(bot, booking):
        if not booking.client_telegram_id:
            return
        reason = booking.deposit_rejection_reason
        await bot.send_message(
            booking.client_telegram_id,
            "❌ <b>Depozit tasdiqlanmadi.</b>\n\n"
            + (f"<b>Sabab:</b> {reason}\n\n" if reason else "")
            + "Iltimos, to'g'ri skrinshot yuboring yoki menejer bilan bog'laning.",
        )

    await _safe("announce_deposit_rejected", _with_booking(booking_id, action))


async def announce_rescheduled(booking_id: int) -> None:
    async def action(bot, booking):
        if not booking.client_telegram_id:
            return
        old = booking.rescheduled_from_date
        reason = booking.reschedule_reason
        await bot.send_message(
            booking.client_telegram_id,
            "🔄 <b>Buyurtmangiz sanasi o'zgartirildi.</b>\n\n"
            f"<b>To'yxona:</b> {booking.venue.name if booking.venue else '—'}\n"
            + (f"<b>Eski sana:</b> {format_date_uz_notification(old)}\n" if old else "")
            + f"<b>Yangi sana:</b> {format_date_uz_notification(booking.date)}"
            + (f"\n\n<b>Sabab:</b> {reason}" if reason else ""),
        )

    await _safe("announce_rescheduled", _with_booking(booking_id, action))


async def announce_cancellation_rejected(booking_id: int) -> None:
    async def action(bot, booking):
        if not booking.client_telegram_id:
            return
        await bot.send_message(
            booking.client_telegram_id,
            "↩️ <b>Bekor qilish so'rovingiz qabul qilinmadi.</b>\n\n"
            f"<b>To'yxona:</b> {booking.venue.name if booking.venue else '—'}\n"
            f"<b>Sana:</b> {format_date_uz_notification(booking.date)}\n\n"
            "Buyurtmangiz kuchida qolmoqda. Savollar bo'lsa menejer bilan bog'laning.",
        )

    await _safe("announce_cancellation_rejected", _with_booking(booking_id, action))


async def announce_client_message(booking_id: int, text: str) -> None:
    async def action(bot, booking):
        if not booking.client_telegram_id:
            return
        await bot.send_message(
            booking.client_telegram_id,
            f"💬 <b>Menejerdan xabar</b>\n\n{text}",
        )

    await _safe("announce_client_message", _with_booking(booking_id, action))
