from __future__ import annotations

import datetime
from urllib.parse import quote

from pydantic import BaseModel, ConfigDict, Field

from src.db.models import Booking, Venue
from src.services.booking_service import status_label_uz


class ApiModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Reference data
# ---------------------------------------------------------------------------

def media_url(file_ref: str) -> str:
    """Build the API path that serves a Telegram file_id (or a seeded local path)."""
    return f"/api/v1/media/{quote(file_ref, safe='')}"


def split_photo_refs(raw: str | None) -> list[str]:
    """`venues.photo_file_ids` is a comma-separated blob of file_ids or paths."""
    if not raw:
        return []
    return [ref.strip() for ref in raw.split(",") if ref.strip()]


class EventTypeOut(ApiModel):
    id: int
    name: str


class FaqOut(ApiModel):
    id: int
    question: str
    answer: str


class VenueSummary(ApiModel):
    id: int
    name: str
    capacity: int | None = None
    description: str | None = None
    photos: list[str] = Field(default_factory=list)
    #: Base per-guest price. Null means "ask us" — never render 0.
    price_per_guest: int | None = None
    min_total: int | None = None

    @classmethod
    def from_venue(cls, venue: Venue) -> "VenueSummary":
        return cls(
            id=venue.id,
            name=venue.name,
            capacity=venue.capacity,
            description=venue.description,
            photos=[media_url(ref) for ref in split_photo_refs(venue.photo_file_ids)],
            price_per_guest=venue.price_per_guest,
            min_total=venue.min_total,
        )


class VenueDetail(VenueSummary):
    location_url: str | None = None
    channel_url: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    deposit_card_number: str | None = None
    deposit_receiver_name: str | None = None
    recommended_deposit_amount: int | None = None
    deposit_deadline_hours: int | None = None

    @classmethod
    def from_venue(cls, venue: Venue) -> "VenueDetail":
        return cls(
            id=venue.id,
            name=venue.name,
            capacity=venue.capacity,
            description=venue.description,
            photos=[media_url(ref) for ref in split_photo_refs(venue.photo_file_ids)],
            price_per_guest=venue.price_per_guest,
            min_total=venue.min_total,
            location_url=venue.location_url,
            channel_url=venue.channel_url,
            latitude=venue.latitude,
            longitude=venue.longitude,
            deposit_card_number=venue.deposit_card_number,
            deposit_receiver_name=venue.deposit_receiver_name,
            recommended_deposit_amount=venue.recommended_deposit_amount,
            deposit_deadline_hours=venue.deposit_deadline_hours,
        )


class QuoteOut(BaseModel):
    """A price estimate for a venue on a date, for a party size."""

    price_per_guest: int
    guest_count: int | None = None
    subtotal: int | None = None
    min_total: int | None = None
    total: int | None = None
    min_applied: bool = False
    rule_name: str | None = None

    @classmethod
    def from_quote(cls, quote) -> "QuoteOut":
        return cls(
            price_per_guest=quote.price_per_guest,
            guest_count=quote.guest_count,
            subtotal=quote.subtotal,
            min_total=quote.min_total,
            total=quote.total,
            min_applied=quote.min_applied,
            rule_name=quote.rule_name,
        )


class MeOut(ApiModel):
    telegram_id: int
    full_name: str | None = None
    phone_number: str | None = None
    language: str | None = None


class AvailabilityOut(BaseModel):
    """Blocked dates for a venue over a range.

    Deliberately a map of date -> object rather than a bare list, so per-day
    detail (time slots, prices) can be added later without breaking clients.
    """

    venue_id: int
    start: datetime.date
    end: datetime.date
    days: dict[str, dict[str, str]]


# ---------------------------------------------------------------------------
# Bookings
# ---------------------------------------------------------------------------

class BookingCreate(BaseModel):
    venue_id: int
    event_type_id: int
    date: datetime.date
    client_name: str = Field(min_length=3, max_length=100)
    client_phone: str = Field(min_length=9, max_length=32)
    guest_count: int | None = Field(default=None, gt=0, le=10000)


class TimelineEntry(ApiModel):
    action: str
    to_status: str | None = None
    note: str | None = None
    created_at: datetime.datetime | None = None


class NoteOut(ApiModel):
    id: int
    text: str
    created_at: datetime.datetime | None = None


class BookingSummary(ApiModel):
    id: int
    date: datetime.date
    status: str
    status_label: str
    venue_id: int
    venue_name: str | None = None
    event_type_name: str | None = None
    guest_count: int | None = None
    deposit_status: str | None = None

    @classmethod
    def from_booking(cls, booking: Booking) -> "BookingSummary":
        return cls(
            id=booking.id,
            date=booking.date,
            status=str(booking.status),
            status_label=status_label_uz(booking.status),
            venue_id=booking.venue_id,
            venue_name=booking.venue.name if booking.venue else None,
            event_type_name=booking.event_type.name if booking.event_type else None,
            guest_count=booking.guest_count,
            deposit_status=str(booking.deposit_status) if booking.deposit_status else None,
        )


class BookingDetail(BookingSummary):
    client_name: str | None = None
    client_phone: str | None = None
    hold_expires_at: datetime.datetime | None = None
    deposit_deadline_at: datetime.datetime | None = None
    deposit_amount: int | None = None
    deposit_paid_amount: int | None = None
    deposit_method: str | None = None
    deposit_rejection_reason: str | None = None
    decline_reason: str | None = None
    cancel_reason: str | None = None
    rescheduled_from_date: datetime.date | None = None
    quoted_price_per_guest: int | None = None
    quoted_total: int | None = None
    can_submit_deposit: bool = False
    can_request_cancellation: bool = False
    venue: VenueDetail | None = None
    messages: list[NoteOut] = Field(default_factory=list)
    timeline: list[TimelineEntry] = Field(default_factory=list)


class CancellationRequestIn(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


# ---------------------------------------------------------------------------
# Waitlist
# ---------------------------------------------------------------------------

class WaitlistJoinIn(BaseModel):
    venue_id: int
    date: datetime.date
    client_name: str | None = Field(default=None, max_length=100)
    client_phone: str | None = Field(default=None, max_length=32)
    guest_count: int | None = Field(default=None, gt=0, le=10000)


class WaitlistEntryOut(ApiModel):
    id: int
    venue_id: int
    venue_name: str | None = None
    date: datetime.date
    status: str
    guest_count: int | None = None
    created_at: datetime.datetime | None = None
    notified_at: datetime.datetime | None = None

    @classmethod
    def from_entry(cls, entry) -> "WaitlistEntryOut":
        return cls(
            id=entry.id,
            venue_id=entry.venue_id,
            venue_name=entry.venue.name if entry.venue else None,
            date=entry.date,
            status=str(entry.status),
            guest_count=entry.guest_count,
            created_at=entry.created_at,
            notified_at=entry.notified_at,
        )
