from __future__ import annotations

import datetime
from typing import List, Sequence
from sqlalchemy import func, or_, select, extract
from sqlalchemy.orm import selectinload
from src.repositories.base import BaseRepository
from src.db.models import Booking, blocking_booking_conditions
from src.db.enums import ACTIVE_BOOKING_STATUSES, BookingStatus

class BookingRepository(BaseRepository[Booking]):
    def __init__(self, session):
        super().__init__(session, Booking)

    async def get_monthly_bookings(self, venue_id: int, year: int, month: int) -> List[Booking]:
        stmt = (
            select(Booking)
            .where(
                Booking.venue_id == venue_id,
                extract('year', Booking.date) == year,
                extract('month', Booking.date) == month,
                Booking.status.in_(ACTIVE_BOOKING_STATUSES)
            )
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_booked_day_numbers(self, venue_id: int, year: int, month: int) -> List[int]:
        """Day numbers blocked in this month — drives the bot's calendar."""
        stmt = (
            select(extract('day', Booking.date))
            .where(
                Booking.venue_id == venue_id,
                extract('year', Booking.date) == year,
                extract('month', Booking.date) == month,
                *blocking_booking_conditions(datetime.datetime.now(datetime.timezone.utc)),
            )
        )
        result = await self.session.execute(stmt)
        return [int(day) for day in result.scalars().all()]

    async def get_booked_dates(self, venue_id: int, year: int, month: int) -> List[int]:
         # Alias for backward compatibility if needed, but better use get_booked_day_numbers
         return await self.get_booked_day_numbers(venue_id, year, month)

    async def get_booking_by_date(self, venue_id: int, date) -> Booking | None:
        stmt = (
            select(Booking)
            .where(
                Booking.venue_id == venue_id,
                Booking.date == date,
                *blocking_booking_conditions(datetime.datetime.now(datetime.timezone.utc)),
            )
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_user_bookings(self, telegram_id: int) -> List[Booking]:
        stmt = (
            select(Booking)
            .where(Booking.client_telegram_id == telegram_id)
            .options(selectinload(Booking.venue), selectinload(Booking.event_type))
            .order_by(Booking.date.desc(), Booking.created_at.desc())
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_user_booking_detail(self, telegram_id: int, booking_id: int) -> Booking | None:
        stmt = (
            select(Booking)
            .where(Booking.id == booking_id, Booking.client_telegram_id == telegram_id)
            .options(
                selectinload(Booking.venue),
                selectinload(Booking.event_type),
                selectinload(Booking.status_history),
                selectinload(Booking.booking_notes),
            )
            # Sessions use expire_on_commit=False, so without this a booking
            # already in the identity map would keep stale collections and the
            # caller would not see a change made moments earlier.
            .execution_options(populate_existing=True)
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_blocked_dates_in_range(
        self,
        venue_id: int,
        start: datetime.date,
        end: datetime.date,
    ) -> List[datetime.date]:
        """Dates in [start, end] blocked by an active booking, for one venue.

        The Mini App calendar prefetches whole ranges rather than one month at
        a time, so this returns real dates instead of the bare day numbers
        `get_booked_day_numbers` produces.
        """
        stmt = (
            select(Booking.date)
            .where(
                Booking.venue_id == venue_id,
                Booking.date >= start,
                Booking.date <= end,
                # Same rule the service uses, so the calendar and a booking
                # attempt never disagree about whether a date is free.
                *blocking_booking_conditions(datetime.datetime.now(datetime.timezone.utc)),
            )
            .order_by(Booking.date)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def search_admin_bookings(
        self,
        statuses: Sequence[BookingStatus] | None = None,
        venue_id: int | None = None,
        date_from: datetime.date | None = None,
        date_to: datetime.date | None = None,
        query: str | None = None,
        offset: int = 0,
        limit: int = 25,
    ) -> tuple[List[Booking], int]:
        """Filtered, paginated booking search for the admin dashboard.

        Returns (rows, total_matching_count) so the UI can paginate.
        """
        conditions = []
        if statuses:
            conditions.append(Booking.status.in_(list(statuses)))
        if venue_id is not None:
            conditions.append(Booking.venue_id == venue_id)
        if date_from is not None:
            conditions.append(Booking.date >= date_from)
        if date_to is not None:
            conditions.append(Booking.date <= date_to)
        if query:
            pattern = f"%{query.strip()}%"
            conditions.append(
                or_(
                    Booking.client_name.ilike(pattern),
                    Booking.client_phone.ilike(pattern),
                )
            )

        total = await self.session.scalar(
            select(func.count()).select_from(Booking).where(*conditions)
        )

        stmt = (
            select(Booking)
            .where(*conditions)
            .options(selectinload(Booking.venue), selectinload(Booking.event_type))
            .order_by(Booking.date.desc(), Booking.id.desc())
            .offset(offset)
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all()), int(total or 0)

    async def get_admin_queue(self, statuses: list[BookingStatus], offset: int = 0, limit: int = 5) -> List[Booking]:
        stmt = (
            select(Booking)
            .where(Booking.status.in_(statuses))
            .options(selectinload(Booking.venue), selectinload(Booking.event_type))
            .order_by(Booking.created_at.asc())
            .offset(offset)
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()
