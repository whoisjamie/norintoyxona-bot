from __future__ import annotations

import datetime

from pydantic import BaseModel, ConfigDict, Field

from src.api.schemas import ApiModel, BookingSummary, VenueDetail
from src.db.models import Booking


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

class LoginWidgetPayload(BaseModel):
    """Raw fields the Telegram Login Widget posts. Signature-checked server-side."""

    model_config = ConfigDict(extra="allow")

    id: int
    auth_date: int
    hash: str
    first_name: str | None = None
    last_name: str | None = None
    username: str | None = None
    photo_url: str | None = None


class AdminSession(BaseModel):
    access_token: str
    expires_in: int
    telegram_id: int
    role: str


class AdminMe(BaseModel):
    telegram_id: int
    role: str
    is_owner: bool


# ---------------------------------------------------------------------------
# Bookings
# ---------------------------------------------------------------------------

class AdminBookingRow(BookingSummary):
    client_name: str | None = None
    client_phone: str | None = None
    created_at: datetime.datetime | None = None
    hold_expires_at: datetime.datetime | None = None
    deposit_deadline_at: datetime.datetime | None = None

    @classmethod
    def from_booking(cls, booking: Booking) -> "AdminBookingRow":
        base = BookingSummary.from_booking(booking)
        return cls(
            **base.model_dump(),
            client_name=booking.client_name,
            client_phone=booking.client_phone,
            created_at=booking.created_at,
            hold_expires_at=booking.hold_expires_at,
            deposit_deadline_at=booking.deposit_deadline_at,
        )


class AdminBookingPage(BaseModel):
    items: list[AdminBookingRow]
    total: int
    page: int
    page_size: int


class AdminNote(ApiModel):
    id: int
    text: str
    visible_to_client: bool
    author_admin_telegram_id: int | None = None
    created_at: datetime.datetime | None = None
    edited_at: datetime.datetime | None = None


class AdminHistoryEntry(ApiModel):
    id: int
    action: str
    from_status: str | None = None
    to_status: str | None = None
    actor_type: str | None = None
    actor_telegram_id: int | None = None
    note: str | None = None
    visible_to_client: bool = False
    created_at: datetime.datetime | None = None


class AdminAuditEntry(ApiModel):
    id: int
    admin_telegram_id: int
    action: str
    old_values: str | None = None
    new_values: str | None = None
    note: str | None = None
    created_at: datetime.datetime | None = None


class WaitlistWatcher(ApiModel):
    """Someone waiting on this venue/date — a lead if the booking falls through."""

    id: int
    client_telegram_id: int
    client_name: str | None = None
    client_phone: str | None = None
    guest_count: int | None = None
    status: str
    created_at: datetime.datetime | None = None
    notified_at: datetime.datetime | None = None


class AdminBookingDetail(AdminBookingRow):
    deposit_amount: int | None = None
    deposit_paid_amount: int | None = None
    deposit_method: str | None = None
    deposit_proof_url: str | None = None
    deposit_rejection_reason: str | None = None
    decline_reason: str | None = None
    cancel_reason: str | None = None
    cancellation_request_reason: str | None = None
    reschedule_reason: str | None = None
    rescheduled_from_date: datetime.date | None = None
    quoted_price_per_guest: int | None = None
    quoted_total: int | None = None
    venue: VenueDetail | None = None
    notes: list[AdminNote] = Field(default_factory=list)
    history: list[AdminHistoryEntry] = Field(default_factory=list)
    audit_log: list[AdminAuditEntry] = Field(default_factory=list)
    waitlist: list[WaitlistWatcher] = Field(default_factory=list)


class CalendarDay(BaseModel):
    date: datetime.date
    booking_id: int
    waiting_count: int = 0
    status: str
    status_label: str
    client_name: str | None = None
    event_type_name: str | None = None


class AdminCalendar(BaseModel):
    venue_id: int | None
    year: int
    month: int
    days: list[CalendarDay]


class AdminStats(BaseModel):
    by_status: dict[str, int]
    upcoming_30_days: int
    needs_action: int
    top_venue: str | None = None
    top_event_type: str | None = None


# ---------------------------------------------------------------------------
# Action payloads
# ---------------------------------------------------------------------------

class ReasonPayload(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class ReschedulePayload(BaseModel):
    date: datetime.date
    reason: str | None = Field(default=None, max_length=500)


class NotePayload(BaseModel):
    text: str = Field(min_length=2, max_length=1500)


class PriceRuleOut(ApiModel):
    id: int
    name: str
    weekdays: str | None = None
    date_from: datetime.date | None = None
    date_to: datetime.date | None = None
    price_per_guest: int
    min_total: int | None = None
    priority: int
    is_active: bool


class PriceRulePayload(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    #: ISO weekdays, Monday=1 … Sunday=7, e.g. "6,7". Empty means every day.
    weekdays: str | None = Field(default=None, max_length=20)
    date_from: datetime.date | None = None
    date_to: datetime.date | None = None
    price_per_guest: int = Field(gt=0, le=1_000_000_000)
    min_total: int | None = Field(default=None, ge=0, le=1_000_000_000)
    priority: int = Field(default=0, ge=0, le=1000)
    is_active: bool = True


class VenueUpdatePayload(BaseModel):
    price_per_guest: int | None = Field(default=None, ge=0, le=1_000_000_000)
    min_total: int | None = Field(default=None, ge=0, le=1_000_000_000)
    deposit_card_number: str | None = Field(default=None, max_length=64)
    deposit_receiver_name: str | None = Field(default=None, max_length=100)
    recommended_deposit_amount: int | None = Field(default=None, ge=0, le=1_000_000_000)
    deposit_deadline_hours: int | None = Field(default=None, ge=1, le=720)
    description: str | None = None
    capacity: int | None = Field(default=None, ge=1, le=100_000)
