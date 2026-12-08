# FILE: src/database/models.py
# (This is the full, final, correct version)

import datetime
from sqlalchemy import (
    BigInteger, Boolean, Date, Float, ForeignKey, Integer, String, Text, DateTime, func, or_, text
)
from src.db.enums import (
    ACTIVE_BOOKING_STATUSES,
    BookingStatus,
    DepositStatus,
    WaitlistStatus,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

# Corrected import for our renamed package
from src.db.database import Base

class Venue(Base):
    __tablename__ = "venues"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    capacity: Mapped[int] = mapped_column(Integer, nullable=True)
    description: Mapped[str] = mapped_column(Text, nullable=True)
    location_url: Mapped[str] = mapped_column(String(255), nullable=True)
    channel_url: Mapped[str] = mapped_column(String(255), nullable=True)

    # New columns for the UI Upgrade
    photo_file_ids: Mapped[str] = mapped_column(Text, nullable=True)
    latitude: Mapped[float] = mapped_column(Float, nullable=True)
    longitude: Mapped[float] = mapped_column(Float, nullable=True)
    deposit_card_number: Mapped[str] = mapped_column(String(64), nullable=True)
    deposit_receiver_name: Mapped[str] = mapped_column(String(100), nullable=True)
    recommended_deposit_amount: Mapped[int] = mapped_column(Integer, nullable=True)
    deposit_deadline_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=24, server_default="24")

    # Pricing. Uzbek wedding venues quote per guest because catering dominates
    # the cost, but they also advertise a floor ("paketlarimiz N so'mdan").
    # Both are covered by one rule: total = max(guests * per_guest, min_total).
    price_per_guest: Mapped[int] = mapped_column(Integer, nullable=True)
    min_total: Mapped[int] = mapped_column(Integer, nullable=True)

    bookings: Mapped[list["Booking"]] = relationship(back_populates="venue")
    price_rules: Mapped[list["VenuePriceRule"]] = relationship(
        back_populates="venue", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Venue(id={self.id}, name='{self.name}')>"

class Admin(Base):
    __tablename__ = "admins"
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, unique=True)
    role: Mapped[str] = mapped_column(String(50), default='owner', nullable=False)
    def __repr__(self) -> str:
        return f"<Admin(user_id={self.user_id}, role='{self.role}')>"

class User(Base):
    __tablename__ = "users"
    telegram_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, unique=True)
    full_name: Mapped[str] = mapped_column(String(100), nullable=True)
    phone_number: Mapped[str] = mapped_column(String(20), nullable=True)
    language: Mapped[str] = mapped_column(String(10), default='uz', nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), default=func.now()
    )

    def __repr__(self) -> str:
        return f"<User(id={self.telegram_id}, name='{self.full_name}')>"

class EventType(Base):
    __tablename__ = "event_types"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    def __repr__(self) -> str:
        return f"<EventType(id={self.id}, name='{self.name}')>"

class Booking(Base):
    __tablename__ = "bookings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    date: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    status: Mapped[BookingStatus] = mapped_column(String, default=BookingStatus.HELD, nullable=False)
    client_name: Mapped[str] = mapped_column(String(100), nullable=False)
    client_phone: Mapped[str] = mapped_column(String(20), nullable=False)
    guest_count: Mapped[int] = mapped_column(Integer, nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=True)
    admin_notes: Mapped[str] = mapped_column(Text, nullable=True)
    client_visible_notes: Mapped[str] = mapped_column(Text, nullable=True)
    decline_reason: Mapped[str] = mapped_column(Text, nullable=True)
    cancel_reason: Mapped[str] = mapped_column(Text, nullable=True)
    cancellation_requested_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    cancellation_request_reason: Mapped[str] = mapped_column(Text, nullable=True)
    cancellation_requested_from_status: Mapped[str] = mapped_column(String(30), nullable=True)
    cancellation_rejected_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    rescheduled_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    rescheduled_from_date: Mapped[datetime.date] = mapped_column(Date, nullable=True)
    reschedule_reason: Mapped[str] = mapped_column(Text, nullable=True)
    client_telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), default=func.now()
    )
    requested_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), default=func.now()
    )
    hold_expires_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    deposit_requested_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    deposit_deadline_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    deposit_submitted_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    confirmed_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    declined_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    expired_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    deposit_method: Mapped[str] = mapped_column(String(30), nullable=True)
    deposit_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default=DepositStatus.NOT_REQUESTED, server_default=DepositStatus.NOT_REQUESTED
    )
    deposit_amount: Mapped[int] = mapped_column(Integer, nullable=True)
    deposit_paid_amount: Mapped[int] = mapped_column(Integer, nullable=True)
    deposit_proof_file_id: Mapped[str] = mapped_column(String(255), nullable=True)
    deposit_rejection_reason: Mapped[str] = mapped_column(Text, nullable=True)
    # The quote as shown to the client when they booked. Frozen on purpose:
    # changing a venue's price must never rewrite what someone already agreed
    # to, and the admin needs to see the number the client saw.
    quoted_price_per_guest: Mapped[int] = mapped_column(Integer, nullable=True)
    quoted_total: Mapped[int] = mapped_column(Integer, nullable=True)
    deposit_reminder_12h_sent_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    deposit_reminder_2h_sent_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    admin_review_reminder_sent_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    hold_expiring_reminder_sent_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    deposit_proof_reminder_sent_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    event_reminder_week_sent_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    event_reminder_tomorrow_sent_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    venue_id: Mapped[int] = mapped_column(ForeignKey("venues.id"), nullable=False)
    event_type_id: Mapped[int] = mapped_column(ForeignKey("event_types.id"), nullable=False)

    venue: Mapped["Venue"] = relationship(back_populates="bookings")
    event_type: Mapped["EventType"] = relationship()
    status_history: Mapped[list["BookingStatusHistory"]] = relationship(
        back_populates="booking",
        cascade="all, delete-orphan",
        order_by="BookingStatusHistory.created_at.desc()",
    )
    admin_audit_logs: Mapped[list["AdminActionAuditLog"]] = relationship(
        back_populates="booking",
        order_by="AdminActionAuditLog.created_at.desc()",
    )
    booking_notes: Mapped[list["BookingNote"]] = relationship(
        back_populates="booking",
        cascade="all, delete-orphan",
        order_by="BookingNote.created_at.desc()",
    )

    def __repr__(self) -> str:
        return f"<Booking(id={self.id}, venue_id={self.venue_id}, date='{self.date}')>"


class BookingStatusHistory(Base):
    __tablename__ = "booking_status_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    booking_id: Mapped[int] = mapped_column(ForeignKey("bookings.id", ondelete="CASCADE"), nullable=False)
    from_status: Mapped[str] = mapped_column(String(40), nullable=True)
    to_status: Mapped[str] = mapped_column(String(40), nullable=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    actor_type: Mapped[str] = mapped_column(String(30), nullable=False, default="system", server_default="system")
    actor_telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=True)
    note: Mapped[str] = mapped_column(Text, nullable=True)
    visible_to_client: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), default=func.now()
    )

    booking: Mapped["Booking"] = relationship(back_populates="status_history")

    def __repr__(self) -> str:
        return f"<BookingStatusHistory(id={self.id}, booking_id={self.booking_id}, action='{self.action}')>"


class AdminActionAuditLog(Base):
    __tablename__ = "admin_action_audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    admin_telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    booking_id: Mapped[int] = mapped_column(ForeignKey("bookings.id", ondelete="SET NULL"), nullable=True)
    target_type: Mapped[str] = mapped_column(String(60), nullable=True)
    target_id: Mapped[str] = mapped_column(String(80), nullable=True)
    old_values: Mapped[str] = mapped_column(Text, nullable=True)
    new_values: Mapped[str] = mapped_column(Text, nullable=True)
    note: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), default=func.now()
    )

    booking: Mapped["Booking"] = relationship(back_populates="admin_audit_logs")

    def __repr__(self) -> str:
        return f"<AdminActionAuditLog(id={self.id}, admin='{self.admin_telegram_id}', action='{self.action}')>"


class BookingNote(Base):
    __tablename__ = "booking_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    booking_id: Mapped[int] = mapped_column(ForeignKey("bookings.id", ondelete="CASCADE"), nullable=False)
    author_admin_telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    visible_to_client: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    sent_to_client_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    edited_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), default=func.now()
    )

    booking: Mapped["Booking"] = relationship(back_populates="booking_notes")

    def __repr__(self) -> str:
        return f"<BookingNote(id={self.id}, booking_id={self.booking_id}, visible={self.visible_to_client})>"


class FAQ(Base):
    __tablename__ = "faqs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    question: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    def __repr__(self) -> str:
        return f"<FAQ(id={self.id}, question='{self.question[:30]}...')>"


class VenuePriceRule(Base):
    """A per-guest price that overrides the venue's base on matching dates.

    Two things venues actually charge differently for: weekends, and wedding
    season. One rule shape covers both — a weekday mask, an optional date
    window, or both together.

    Absolute prices rather than multipliers: an owner can read "Saturday is
    150 000 per guest" off the screen, whereas "×1.35" needs arithmetic and
    compounds confusingly when rules overlap.
    """

    __tablename__ = "venue_price_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    venue_id: Mapped[int] = mapped_column(
        ForeignKey("venues.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)

    #: Comma-separated ISO weekdays this rule applies to, Monday=1 … Sunday=7.
    #: Empty means every day.
    weekdays: Mapped[str] = mapped_column(String(20), nullable=True)
    #: Optional inclusive season window.
    date_from: Mapped[datetime.date] = mapped_column(Date, nullable=True)
    date_to: Mapped[datetime.date] = mapped_column(Date, nullable=True)

    price_per_guest: Mapped[int] = mapped_column(Integer, nullable=False)
    min_total: Mapped[int] = mapped_column(Integer, nullable=True)

    #: Highest priority wins when several rules match.
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    venue: Mapped["Venue"] = relationship(back_populates="price_rules")

    def __repr__(self) -> str:
        return f"<VenuePriceRule(id={self.id}, name='{self.name}', price={self.price_per_guest})>"


class WaitlistEntry(Base):
    """A client waiting for a taken venue/date to free up.

    When a hold lapses or a booking is cancelled, declined or rescheduled away,
    everyone waiting on that date is told. First to book wins — the entry is a
    lead, not a reservation, and confers no claim on the date.
    """

    __tablename__ = "waitlist_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    venue_id: Mapped[int] = mapped_column(ForeignKey("venues.id"), nullable=False)
    date: Mapped[datetime.date] = mapped_column(Date, nullable=False)

    client_telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    client_name: Mapped[str] = mapped_column(String(100), nullable=True)
    client_phone: Mapped[str] = mapped_column(String(32), nullable=True)
    guest_count: Mapped[int] = mapped_column(Integer, nullable=True)

    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=WaitlistStatus.ACTIVE
    )

    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    notified_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cancelled_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    #: Set when the client actually booked the date they were waiting for.
    converted_booking_id: Mapped[int] = mapped_column(
        ForeignKey("bookings.id", ondelete="SET NULL"), nullable=True
    )

    venue: Mapped["Venue"] = relationship(lazy="selectin")

    def __repr__(self) -> str:
        return (
            f"<WaitlistEntry(id={self.id}, venue_id={self.venue_id}, "
            f"date='{self.date}', status='{self.status}')>"
        )


def blocking_booking_conditions(now: datetime.datetime):
    """Conditions under which a booking still blocks its venue and date.

    An active booking normally blocks. The exception is a hold whose deadline
    has already passed: it stops blocking immediately, even though the
    scheduled sweeper has not yet flipped it to EXPIRED. Without this a lapsed
    hold would keep a date looking busy for up to 30 minutes.

    Reads use this so they never have to write. The write path
    (`BookingService.create_soft_hold`) still calls `expire_stale_holds()`
    first, because the partial unique index `uq_bookings_active_venue_date`
    has no notion of expiry and would otherwise reject the insert.
    """
    return (
        Booking.status.in_(ACTIVE_BOOKING_STATUSES),
        or_(
            Booking.status.notin_([BookingStatus.HELD, BookingStatus.DEPOSIT_PENDING]),
            Booking.hold_expires_at.is_(None),
            Booking.hold_expires_at >= now,
        ),
    )
