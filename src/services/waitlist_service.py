"""Waitlist domain logic.

A waitlist entry is a lead, not a reservation. When a date frees up everyone
waiting on it is told at once and the first to book wins — nobody holds a claim
on a date they have not paid a deposit for.

Freed dates are found by a periodic sweep rather than by hooking every
transition that can release one (hold expiry, cancel, decline, reschedule, and
the same four again from the admin API). The sweep cannot miss a path, needs no
changes when a new one is added, and retries itself if a notification fails.
The cost is up to one sweep interval of delay, which is immaterial for a
wedding booked months ahead.
"""

from __future__ import annotations

import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.enums import OPEN_WAITLIST_STATUSES, WaitlistStatus
from src.db.models import Booking, WaitlistEntry, blocking_booking_conditions
from src.services.booking_service import now_utc


class WaitlistError(Exception):
    """Raised when a waitlist operation is not allowed."""


class DateIsFreeError(WaitlistError):
    """The date is available — the client should book it, not wait for it."""


class WaitlistService:
    def __init__(self, session: AsyncSession):
        self.session = session

    # ------------------------------------------------------------------
    # Client operations
    # ------------------------------------------------------------------

    async def join(
        self,
        venue_id: int,
        date: datetime.date,
        client_telegram_id: int,
        client_name: str | None = None,
        client_phone: str | None = None,
        guest_count: int | None = None,
    ) -> WaitlistEntry:
        """Add a client to the waitlist for a taken date.

        Idempotent: joining twice returns the existing entry rather than
        creating a duplicate or raising, because a client tapping the button
        again means "am I on the list?", not "put me on twice".
        """
        if date <= datetime.date.today():
            raise WaitlistError("Faqat kelajakdagi sanalar uchun navbatga yozilish mumkin.")

        if await self._is_date_free(venue_id, date):
            raise DateIsFreeError("Bu sana bo'sh — navbatsiz band qilishingiz mumkin.")

        existing = await self._get_open_entry(venue_id, date, client_telegram_id)
        if existing:
            return existing

        entry = WaitlistEntry(
            venue_id=venue_id,
            date=date,
            client_telegram_id=client_telegram_id,
            client_name=client_name,
            client_phone=client_phone,
            guest_count=guest_count,
            status=WaitlistStatus.ACTIVE,
        )
        self.session.add(entry)
        await self.session.flush()
        return entry

    async def leave(self, entry_id: int, client_telegram_id: int) -> WaitlistEntry:
        entry = await self.session.get(WaitlistEntry, entry_id)
        if not entry:
            raise WaitlistError("Navbat yozuvi topilmadi.")
        if entry.client_telegram_id != client_telegram_id:
            raise WaitlistError("Bu yozuv boshqa foydalanuvchiga tegishli.")
        if WaitlistStatus(entry.status) not in OPEN_WAITLIST_STATUSES:
            return entry

        entry.status = WaitlistStatus.CANCELLED
        entry.cancelled_at = now_utc()
        await self.session.flush()
        return entry

    async def list_for_client(self, client_telegram_id: int) -> list[WaitlistEntry]:
        result = await self.session.execute(
            select(WaitlistEntry)
            .where(
                WaitlistEntry.client_telegram_id == client_telegram_id,
                WaitlistEntry.status.in_(list(OPEN_WAITLIST_STATUSES)),
                WaitlistEntry.date >= datetime.date.today(),
            )
            .order_by(WaitlistEntry.date)
        )
        return list(result.scalars().all())

    # ------------------------------------------------------------------
    # Admin views
    # ------------------------------------------------------------------

    async def list_for_date(self, venue_id: int, date: datetime.date) -> list[WaitlistEntry]:
        """Who is waiting on this venue/date, oldest first."""
        result = await self.session.execute(
            select(WaitlistEntry)
            .where(
                WaitlistEntry.venue_id == venue_id,
                WaitlistEntry.date == date,
                WaitlistEntry.status.in_(list(OPEN_WAITLIST_STATUSES)),
            )
            .order_by(WaitlistEntry.created_at)
        )
        return list(result.scalars().all())

    async def count_for_dates(
        self, venue_id: int, dates: list[datetime.date]
    ) -> dict[datetime.date, int]:
        """Waiting counts for several dates at once, for calendars and lists."""
        if not dates:
            return {}
        result = await self.session.execute(
            select(WaitlistEntry.date, WaitlistEntry.id).where(
                WaitlistEntry.venue_id == venue_id,
                WaitlistEntry.date.in_(dates),
                WaitlistEntry.status.in_(list(OPEN_WAITLIST_STATUSES)),
            )
        )
        counts: dict[datetime.date, int] = {}
        for day, _ in result:
            counts[day] = counts.get(day, 0) + 1
        return counts

    # ------------------------------------------------------------------
    # Sweeper support
    # ------------------------------------------------------------------

    async def find_entries_for_freed_dates(self, limit: int = 200) -> list[WaitlistEntry]:
        """Active entries whose date is no longer blocked.

        Only ACTIVE entries qualify: once notified, an entry moves to NOTIFIED
        and is never picked up again, so a date that frees, refills and frees
        again does not spam the same client.
        """
        blocking = select(Booking.id).where(
            Booking.venue_id == WaitlistEntry.venue_id,
            Booking.date == WaitlistEntry.date,
            *blocking_booking_conditions(now_utc()),
        )
        result = await self.session.execute(
            select(WaitlistEntry)
            .where(
                WaitlistEntry.status == WaitlistStatus.ACTIVE,
                WaitlistEntry.date > datetime.date.today(),
                ~blocking.exists(),
            )
            .order_by(WaitlistEntry.created_at)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def mark_notified(self, entry: WaitlistEntry) -> None:
        entry.status = WaitlistStatus.NOTIFIED
        entry.notified_at = now_utc()

    async def expire_past_entries(self) -> int:
        """Close out entries whose date has passed without ever freeing up."""
        result = await self.session.execute(
            select(WaitlistEntry).where(
                WaitlistEntry.status.in_(list(OPEN_WAITLIST_STATUSES)),
                WaitlistEntry.date < datetime.date.today(),
            )
        )
        entries = list(result.scalars().all())
        for entry in entries:
            entry.status = WaitlistStatus.EXPIRED
        if entries:
            await self.session.flush()
        return len(entries)

    async def mark_converted(self, booking: Booking) -> int:
        """Close the booker's own waitlist entry once they secure the date.

        Only theirs: everyone else stays on the list, because this booking is
        still only a hold and may itself lapse.
        """
        if not booking.client_telegram_id:
            return 0

        entry = await self._get_open_entry(
            booking.venue_id, booking.date, booking.client_telegram_id
        )
        if not entry:
            return 0

        entry.status = WaitlistStatus.CONVERTED
        entry.converted_booking_id = booking.id
        await self.session.flush()
        return 1

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    async def _is_date_free(self, venue_id: int, date: datetime.date) -> bool:
        blocking = await self.session.scalar(
            select(Booking.id).where(
                Booking.venue_id == venue_id,
                Booking.date == date,
                *blocking_booking_conditions(now_utc()),
            )
        )
        return blocking is None

    async def _get_open_entry(
        self, venue_id: int, date: datetime.date, client_telegram_id: int
    ) -> WaitlistEntry | None:
        return await self.session.scalar(
            select(WaitlistEntry).where(
                WaitlistEntry.venue_id == venue_id,
                WaitlistEntry.date == date,
                WaitlistEntry.client_telegram_id == client_telegram_id,
                WaitlistEntry.status.in_(list(OPEN_WAITLIST_STATUSES)),
            )
        )
