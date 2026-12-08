from __future__ import annotations

import datetime

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from src.api.deps import SessionDep, UserDep
from src.api.schemas import (
    AvailabilityOut,
    EventTypeOut,
    FaqOut,
    MeOut,
    QuoteOut,
    VenueDetail,
    VenueSummary,
)
from src.db.models import FAQ, EventType, Venue
from src.repositories.booking import BookingRepository
from src.services.pricing_service import PricingService

router = APIRouter()

# A client cannot usefully see further out than this, and it bounds the query.
MAX_AVAILABILITY_DAYS = 400


@router.get("/me", response_model=MeOut)
async def get_me(user: UserDep) -> MeOut:
    """The caller's saved profile, used to prefill the booking form."""
    return MeOut.model_validate(user)


@router.get("/venues", response_model=list[VenueSummary])
async def list_venues(session: SessionDep, _: UserDep) -> list[VenueSummary]:
    result = await session.execute(select(Venue).order_by(Venue.name))
    return [VenueSummary.from_venue(v) for v in result.scalars().all()]


@router.get("/venues/{venue_id}", response_model=VenueDetail)
async def get_venue(venue_id: int, session: SessionDep, _: UserDep) -> VenueDetail:
    venue = await session.get(Venue, venue_id)
    if not venue:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "To'yxona topilmadi.")
    return VenueDetail.from_venue(venue)


@router.get("/venues/{venue_id}/availability", response_model=AvailabilityOut)
async def get_availability(
    venue_id: int,
    session: SessionDep,
    _: UserDep,
    start: datetime.date = Query(alias="from"),
    end: datetime.date = Query(alias="to"),
) -> AvailabilityOut:
    """Which dates in a range are unavailable, and why.

    A day is "past" if it is today or earlier — `create_soft_hold` only accepts
    strictly future dates, so today is never bookable.
    """
    if end < start:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "'to' must not precede 'from'.")
    if (end - start).days > MAX_AVAILABILITY_DAYS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Range must not exceed {MAX_AVAILABILITY_DAYS} days.",
        )

    venue = await session.get(Venue, venue_id)
    if not venue:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "To'yxona topilmadi.")

    repo = BookingRepository(session)
    blocked = set(await repo.get_blocked_dates_in_range(venue_id, start, end))

    today = datetime.date.today()
    days: dict[str, dict[str, str]] = {}
    cursor = start
    while cursor <= end:
        if cursor <= today:
            days[cursor.isoformat()] = {"status": "past"}
        elif cursor in blocked:
            days[cursor.isoformat()] = {"status": "booked"}
        cursor += datetime.timedelta(days=1)

    return AvailabilityOut(venue_id=venue_id, start=start, end=end, days=days)


@router.get("/venues/{venue_id}/quote", response_model=QuoteOut)
async def get_quote(
    venue_id: int,
    session: SessionDep,
    _: UserDep,
    date: datetime.date | None = None,
    guest_count: int | None = Query(default=None, gt=0, le=10000),
) -> QuoteOut:
    """Price estimate for a venue, optionally for a date and party size.

    404 when the venue has no price set — the client should see "ask us"
    rather than a number nobody stands behind.
    """
    venue = await session.get(Venue, venue_id)
    if not venue:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "To'yxona topilmadi.")

    quote = await PricingService(session).quote(venue, date=date, guest_count=guest_count)
    if not quote:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bu to'yxona uchun narx ko'rsatilmagan.")
    return QuoteOut.from_quote(quote)


@router.get("/event-types", response_model=list[EventTypeOut])
async def list_event_types(session: SessionDep, _: UserDep) -> list[EventTypeOut]:
    result = await session.execute(select(EventType).order_by(EventType.id))
    return [EventTypeOut.model_validate(e) for e in result.scalars().all()]


@router.get("/faq", response_model=list[FaqOut])
async def list_faq(session: SessionDep, _: UserDep) -> list[FaqOut]:
    result = await session.execute(select(FAQ).order_by(FAQ.id))
    return [FaqOut.model_validate(f) for f in result.scalars().all()]
