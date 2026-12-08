from __future__ import annotations

import datetime
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.db.enums import ACTIVE_BOOKING_STATUSES, BookingStatus, DepositMethod, DepositStatus
from src.db.models import (
    Booking,
    BookingNote,
    BookingStatusHistory,
    Venue,
    blocking_booking_conditions,
)


DEFAULT_HOLD_HOURS = 24


class BookingConflictError(Exception):
    """Raised when an active booking already blocks the venue/date."""


class InvalidBookingTransitionError(Exception):
    """Raised when a booking status transition is not allowed."""


@dataclass(frozen=True)
class BookingRequest:
    venue_id: int
    event_type_id: int
    date: datetime.date
    client_name: str
    client_phone: str
    guest_count: int | None
    client_telegram_id: int | None


def now_utc() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def status_label_uz(status: str | BookingStatus) -> str:
    labels = {
        BookingStatus.PENDING: "Kutilmoqda",
        BookingStatus.HELD: "Vaqtincha band",
        BookingStatus.DEPOSIT_PENDING: "Depozit kutilmoqda",
        BookingStatus.DEPOSIT_SUBMITTED: "Depozit tekshirilyapti",
        BookingStatus.CANCELLATION_REQUESTED: "Bekor qilish so'ralgan",
        BookingStatus.BOOKED: "Tasdiqlangan",
        BookingStatus.DECLINED: "Rad etilgan",
        BookingStatus.CANCELLED: "Bekor qilingan",
        BookingStatus.EXPIRED: "Muddati o'tgan",
    }
    return labels.get(BookingStatus(status), str(status)) if status else "Noma'lum"


def is_active_status(status: str | BookingStatus) -> bool:
    return BookingStatus(status) in ACTIVE_BOOKING_STATUSES


class BookingService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def expire_stale_holds(self) -> int:
        now = now_utc()
        result = await self.session.execute(
            select(Booking).where(
                Booking.status.in_([BookingStatus.HELD, BookingStatus.DEPOSIT_PENDING]),
                Booking.hold_expires_at.is_not(None),
                Booking.hold_expires_at < now,
            )
        )
        expired = result.scalars().all()
        for booking in expired:
            previous_status = self._status_value(booking.status)
            booking.status = BookingStatus.EXPIRED
            booking.expired_at = now
            self._record_history(
                booking,
                action="expired",
                from_status=previous_status,
                to_status=BookingStatus.EXPIRED,
                actor_type="system",
                note="Soft hold expired automatically.",
            )
        if expired:
            await self.session.flush()
        return len(expired)

    async def get_active_booking(self, venue_id: int, date: datetime.date) -> Booking | None:
        """The booking blocking this venue/date, if any.

        A pure read: it does not expire anything. Lapsed holds are filtered out
        by the query instead, so rendering a calendar issues no writes. The
        scheduled sweeper still flips them to EXPIRED, and the write path
        expires explicitly before inserting.
        """
        return await self._get_active_booking_without_expiring(venue_id, date)

    async def _get_active_booking_without_expiring(
        self,
        venue_id: int,
        date: datetime.date,
        exclude_booking_id: int | None = None,
    ) -> Booking | None:
        conditions = [
            Booking.venue_id == venue_id,
            Booking.date == date,
            *blocking_booking_conditions(now_utc()),
        ]
        if exclude_booking_id is not None:
            conditions.append(Booking.id != exclude_booking_id)

        result = await self.session.execute(
            select(Booking)
            .where(*conditions)
            .options(selectinload(Booking.venue), selectinload(Booking.event_type))
        )
        return result.scalars().first()

    async def is_date_available(self, venue_id: int, date: datetime.date) -> bool:
        return await self.get_active_booking(venue_id, date) is None

    async def create_soft_hold(self, request: BookingRequest) -> Booking:
        if request.date <= datetime.date.today():
            raise ValueError("Only future dates can be booked.")

        # Expire lapsed holds before inserting. Reads tolerate a lapsed hold,
        # but `uq_bookings_active_venue_date` does not — it would reject this
        # insert while the stale row still carries an active status.
        await self.expire_stale_holds()

        if await self.get_active_booking(request.venue_id, request.date):
            raise BookingConflictError("This venue/date is already blocked.")

        venue = await self.session.get(Venue, request.venue_id)
        hold_hours = venue.deposit_deadline_hours if venue and venue.deposit_deadline_hours else DEFAULT_HOLD_HOURS
        now = now_utc()
        booking = Booking(
            venue_id=request.venue_id,
            event_type_id=request.event_type_id,
            date=request.date,
            status=BookingStatus.HELD,
            client_name=request.client_name,
            client_phone=request.client_phone,
            guest_count=request.guest_count,
            client_telegram_id=request.client_telegram_id,
            requested_at=now,
            hold_expires_at=now + datetime.timedelta(hours=hold_hours),
            deposit_status=DepositStatus.NOT_REQUESTED,
        )
        # Freeze the price the client was shown. A later change to the venue's
        # rate must not rewrite what someone already agreed to.
        if venue:
            from src.services.pricing_service import PricingService

            quote = await PricingService(self.session).quote(
                venue, date=request.date, guest_count=request.guest_count
            )
            if quote:
                booking.quoted_price_per_guest = quote.price_per_guest
                booking.quoted_total = quote.total

        self.session.add(booking)
        await self.session.flush()
        self._record_history(
            booking,
            action="created_hold",
            from_status=None,
            to_status=BookingStatus.HELD,
            actor_type="client",
            actor_telegram_id=request.client_telegram_id,
            note="Client created a booking request.",
        )

        # If this client was waiting on the date, close their own entry so they
        # stop being reminded about a date they just took. Everyone else stays
        # on the list — this is still only a hold and may yet lapse.
        from src.services.waitlist_service import WaitlistService

        await WaitlistService(self.session).mark_converted(booking)
        return booking

    async def request_deposit(self, booking_id: int, actor_telegram_id: int | None = None) -> Booking:
        booking = await self._get_booking_for_update(booking_id)
        if BookingStatus(booking.status) not in {BookingStatus.HELD, BookingStatus.DEPOSIT_SUBMITTED}:
            raise InvalidBookingTransitionError("Deposit can only be requested for held bookings.")

        previous_status = self._status_value(booking.status)
        venue = booking.venue
        hold_hours = venue.deposit_deadline_hours if venue and venue.deposit_deadline_hours else DEFAULT_HOLD_HOURS
        now = now_utc()
        booking.status = BookingStatus.DEPOSIT_PENDING
        booking.deposit_status = DepositStatus.PENDING
        booking.deposit_requested_at = now
        booking.deposit_deadline_at = now + datetime.timedelta(hours=hold_hours)
        booking.hold_expires_at = booking.deposit_deadline_at
        booking.deposit_amount = venue.recommended_deposit_amount if venue else None
        self._record_history(
            booking,
            action="deposit_requested",
            from_status=previous_status,
            to_status=BookingStatus.DEPOSIT_PENDING,
            actor_type="admin",
            actor_telegram_id=actor_telegram_id,
            note="Deposit instructions sent to client.",
            visible_to_client=True,
        )
        await self.session.flush()
        return booking

    async def submit_deposit_proof(
        self,
        booking_id: int,
        file_id: str,
        method: DepositMethod = DepositMethod.TRANSFER,
        paid_amount: int | None = None,
    ) -> Booking:
        paid_amount = self._clean_money_amount(paid_amount)
        booking = await self._get_booking_for_update(booking_id)
        if BookingStatus(booking.status) not in {BookingStatus.HELD, BookingStatus.DEPOSIT_PENDING}:
            raise InvalidBookingTransitionError("Deposit proof can only be submitted for active holds.")

        previous_status = self._status_value(booking.status)
        booking.status = BookingStatus.DEPOSIT_SUBMITTED
        booking.deposit_status = DepositStatus.SUBMITTED
        booking.deposit_method = method
        booking.deposit_proof_file_id = file_id
        booking.deposit_paid_amount = paid_amount
        booking.deposit_submitted_at = now_utc()
        booking.deposit_rejection_reason = None
        amount_note = f"; paid amount: {paid_amount}" if paid_amount else ""
        self._record_history(
            booking,
            action="deposit_submitted",
            from_status=previous_status,
            to_status=BookingStatus.DEPOSIT_SUBMITTED,
            actor_type="client",
            actor_telegram_id=booking.client_telegram_id,
            note=f"Deposit submitted by {method}{amount_note}.",
        )
        await self.session.flush()
        return booking

    async def mark_in_person_deposit(self, booking_id: int, actor_telegram_id: int | None = None) -> Booking:
        booking = await self._get_booking_for_update(booking_id)
        if BookingStatus(booking.status) not in {
            BookingStatus.HELD,
            BookingStatus.DEPOSIT_PENDING,
            BookingStatus.DEPOSIT_SUBMITTED,
        }:
            raise InvalidBookingTransitionError("In-person deposit can only be marked for active holds.")

        now = now_utc()
        previous_status = self._status_value(booking.status)
        booking.deposit_method = DepositMethod.IN_PERSON
        booking.deposit_status = DepositStatus.APPROVED
        booking.deposit_submitted_at = booking.deposit_submitted_at or now
        booking.status = BookingStatus.BOOKED
        booking.confirmed_at = now
        booking.hold_expires_at = None
        self._record_history(
            booking,
            action="in_person_deposit_confirmed",
            from_status=previous_status,
            to_status=BookingStatus.BOOKED,
            actor_type="admin",
            actor_telegram_id=actor_telegram_id,
            note="In-person deposit marked received.",
            visible_to_client=True,
        )
        await self.session.flush()
        return booking

    async def declare_in_person_deposit(self, booking_id: int) -> Booking:
        booking = await self._get_booking_for_update(booking_id)
        if BookingStatus(booking.status) not in {BookingStatus.HELD, BookingStatus.DEPOSIT_PENDING}:
            raise InvalidBookingTransitionError("In-person deposit can only be declared for active holds.")

        previous_status = self._status_value(booking.status)
        booking.status = BookingStatus.DEPOSIT_SUBMITTED
        booking.deposit_status = DepositStatus.SUBMITTED
        booking.deposit_method = DepositMethod.IN_PERSON
        booking.deposit_submitted_at = now_utc()
        booking.deposit_rejection_reason = None
        self._record_history(
            booking,
            action="in_person_deposit_declared",
            from_status=previous_status,
            to_status=BookingStatus.DEPOSIT_SUBMITTED,
            actor_type="client",
            actor_telegram_id=booking.client_telegram_id,
            note="Client chose in-person deposit.",
        )
        await self.session.flush()
        return booking

    async def approve_deposit_and_confirm(self, booking_id: int, actor_telegram_id: int | None = None) -> Booking:
        booking = await self._get_booking_for_update(booking_id)
        if BookingStatus(booking.status) not in {
            BookingStatus.HELD,
            BookingStatus.DEPOSIT_PENDING,
            BookingStatus.DEPOSIT_SUBMITTED,
        }:
            raise InvalidBookingTransitionError("Only active holds can be confirmed.")

        previous_status = self._status_value(booking.status)
        booking.status = BookingStatus.BOOKED
        booking.deposit_status = DepositStatus.APPROVED
        booking.confirmed_at = now_utc()
        booking.hold_expires_at = None
        self._record_history(
            booking,
            action="booking_confirmed",
            from_status=previous_status,
            to_status=BookingStatus.BOOKED,
            actor_type="admin",
            actor_telegram_id=actor_telegram_id,
            note="Deposit approved and booking confirmed.",
            visible_to_client=True,
        )
        await self.session.flush()
        return booking

    async def reject_deposit(
        self,
        booking_id: int,
        reason: str | None = None,
        actor_telegram_id: int | None = None,
    ) -> Booking:
        booking = await self._get_booking_for_update(booking_id)
        if BookingStatus(booking.status) != BookingStatus.DEPOSIT_SUBMITTED:
            raise InvalidBookingTransitionError("Only submitted deposits can be rejected.")

        previous_status = self._status_value(booking.status)
        booking.status = BookingStatus.DEPOSIT_PENDING
        booking.deposit_status = DepositStatus.REJECTED
        booking.deposit_rejection_reason = reason
        booking.deposit_proof_file_id = None
        self._record_history(
            booking,
            action="deposit_rejected",
            from_status=previous_status,
            to_status=BookingStatus.DEPOSIT_PENDING,
            actor_type="admin",
            actor_telegram_id=actor_telegram_id,
            note=reason or "Deposit proof rejected.",
            visible_to_client=True,
        )
        await self.session.flush()
        return booking

    async def decline(
        self,
        booking_id: int,
        reason: str | None = None,
        actor_telegram_id: int | None = None,
    ) -> Booking:
        booking = await self._get_booking_for_update(booking_id)
        if BookingStatus(booking.status) in {
            BookingStatus.BOOKED,
            BookingStatus.CANCELLATION_REQUESTED,
            BookingStatus.CANCELLED,
            BookingStatus.EXPIRED,
        }:
            raise InvalidBookingTransitionError("This booking cannot be declined.")

        previous_status = self._status_value(booking.status)
        booking.status = BookingStatus.DECLINED
        booking.decline_reason = reason
        booking.declined_at = now_utc()
        booking.hold_expires_at = None
        self._record_history(
            booking,
            action="declined",
            from_status=previous_status,
            to_status=BookingStatus.DECLINED,
            actor_type="admin",
            actor_telegram_id=actor_telegram_id,
            note=reason,
            visible_to_client=bool(reason),
        )
        await self.session.flush()
        return booking

    async def request_cancellation(
        self,
        booking_id: int,
        client_telegram_id: int,
        reason: str | None = None,
    ) -> Booking:
        reason = self._clean_optional_reason(reason)
        booking = await self._get_booking_for_update(booking_id)
        status = BookingStatus(booking.status)
        if booking.client_telegram_id != client_telegram_id:
            raise InvalidBookingTransitionError("This booking belongs to another user.")
        if status not in ACTIVE_BOOKING_STATUSES or status == BookingStatus.CANCELLATION_REQUESTED:
            raise InvalidBookingTransitionError("This booking cannot request cancellation.")

        previous_status = status.value
        booking.cancellation_requested_from_status = status.value
        booking.status = BookingStatus.CANCELLATION_REQUESTED
        booking.cancellation_requested_at = now_utc()
        booking.cancellation_request_reason = reason
        booking.cancellation_rejected_at = None
        self._record_history(
            booking,
            action="cancellation_requested",
            from_status=previous_status,
            to_status=BookingStatus.CANCELLATION_REQUESTED,
            actor_type="client",
            actor_telegram_id=client_telegram_id,
            note=reason,
        )
        await self.session.flush()
        return booking

    async def reject_cancellation(
        self,
        booking_id: int,
        reason: str | None = None,
        actor_telegram_id: int | None = None,
    ) -> Booking:
        booking = await self._get_booking_for_update(booking_id)
        if BookingStatus(booking.status) != BookingStatus.CANCELLATION_REQUESTED:
            raise InvalidBookingTransitionError("Only cancellation requests can be rejected.")

        previous_status = self._status_value(booking.status)
        previous_status = booking.cancellation_requested_from_status or BookingStatus.BOOKED.value
        booking.status = BookingStatus(previous_status)
        booking.cancellation_rejected_at = now_utc()
        if reason:
            booking.client_visible_notes = self._append_note(booking.client_visible_notes, reason, actor_telegram_id)
        self._record_history(
            booking,
            action="cancellation_rejected",
            from_status=BookingStatus.CANCELLATION_REQUESTED,
            to_status=previous_status,
            actor_type="admin",
            actor_telegram_id=actor_telegram_id,
            note=reason,
            visible_to_client=bool(reason),
        )
        await self.session.flush()
        return booking

    async def cancel(
        self,
        booking_id: int,
        reason: str | None = None,
        actor_telegram_id: int | None = None,
    ) -> Booking:
        booking = await self._get_booking_for_update(booking_id)
        if BookingStatus(booking.status) in {BookingStatus.DECLINED, BookingStatus.CANCELLED, BookingStatus.EXPIRED}:
            raise InvalidBookingTransitionError("This booking cannot be cancelled.")

        previous_status = self._status_value(booking.status)
        booking.status = BookingStatus.CANCELLED
        booking.cancel_reason = reason
        booking.cancelled_at = now_utc()
        booking.hold_expires_at = None
        self._record_history(
            booking,
            action="cancelled",
            from_status=previous_status,
            to_status=BookingStatus.CANCELLED,
            actor_type="admin",
            actor_telegram_id=actor_telegram_id,
            note=reason,
            visible_to_client=bool(reason),
        )
        await self.session.flush()
        return booking

    async def reschedule(
        self,
        booking_id: int,
        new_date: datetime.date,
        reason: str | None = None,
        actor_telegram_id: int | None = None,
    ) -> Booking:
        reason = self._clean_optional_reason(reason)
        if new_date <= datetime.date.today():
            raise ValueError("Only future dates can be selected.")

        await self.expire_stale_holds()
        booking = await self._get_booking_for_update(booking_id)
        if BookingStatus(booking.status) not in ACTIVE_BOOKING_STATUSES:
            raise InvalidBookingTransitionError("Only active bookings can be rescheduled.")
        if booking.date == new_date:
            raise ValueError("The new date is the same as the current date.")

        conflict = await self._get_active_booking_without_expiring(
            booking.venue_id,
            new_date,
            exclude_booking_id=booking.id,
        )
        if conflict:
            raise BookingConflictError("This venue/date is already blocked.")

        old_date = booking.date
        booking.rescheduled_from_date = booking.date
        booking.date = new_date
        booking.rescheduled_at = now_utc()
        booking.reschedule_reason = reason
        self._record_history(
            booking,
            action="rescheduled",
            from_status=booking.status,
            to_status=booking.status,
            actor_type="admin",
            actor_telegram_id=actor_telegram_id,
            note=f"{old_date.isoformat()} -> {new_date.isoformat()}" + (f"; {reason}" if reason else ""),
            visible_to_client=True,
        )
        await self.session.flush()
        return booking

    async def add_admin_note(
        self,
        booking_id: int,
        note: str,
        actor_telegram_id: int | None = None,
    ) -> BookingNote:
        note = self._clean_note(note)
        booking = await self._get_booking_for_update(booking_id)
        booking_note = BookingNote(
            booking_id=booking.id,
            author_admin_telegram_id=actor_telegram_id or 0,
            text=note,
            visible_to_client=False,
        )
        self.session.add(booking_note)
        await self.session.flush()
        await self._refresh_booking_note_summaries(booking)
        self._record_history(
            booking,
            action="admin_note_added",
            from_status=booking.status,
            to_status=booking.status,
            actor_type="admin",
            actor_telegram_id=actor_telegram_id,
            note=note,
        )
        await self.session.flush()
        return booking_note

    async def add_client_visible_message(
        self,
        booking_id: int,
        message: str,
        actor_telegram_id: int | None = None,
    ) -> BookingNote:
        message = self._clean_note(message)
        booking = await self._get_booking_for_update(booking_id)
        booking_note = BookingNote(
            booking_id=booking.id,
            author_admin_telegram_id=actor_telegram_id or 0,
            text=message,
            visible_to_client=True,
            sent_to_client_at=now_utc(),
        )
        self.session.add(booking_note)
        await self.session.flush()
        await self._refresh_booking_note_summaries(booking)
        self._record_history(
            booking,
            action="client_message_added",
            from_status=booking.status,
            to_status=booking.status,
            actor_type="admin",
            actor_telegram_id=actor_telegram_id,
            note=message,
            visible_to_client=True,
        )
        await self.session.flush()
        return booking_note

    async def edit_booking_note(
        self,
        note_id: int,
        new_text: str,
        actor_telegram_id: int | None = None,
    ) -> BookingNote:
        note = self._clean_note(new_text)
        booking_note = await self._get_note_for_update(note_id)
        if booking_note.deleted_at:
            raise ValueError("Note was deleted.")

        old_text = booking_note.text
        booking_note.text = note
        booking_note.edited_at = now_utc()
        booking = await self._get_booking_for_update(booking_note.booking_id)
        await self._refresh_booking_note_summaries(booking)
        self._record_history(
            booking,
            action="client_message_edited" if booking_note.visible_to_client else "admin_note_edited",
            from_status=booking.status,
            to_status=booking.status,
            actor_type="admin",
            actor_telegram_id=actor_telegram_id,
            note=f"{old_text[:120]} -> {note[:120]}",
            visible_to_client=booking_note.visible_to_client,
        )
        await self.session.flush()
        return booking_note

    async def delete_booking_note(
        self,
        note_id: int,
        actor_telegram_id: int | None = None,
    ) -> BookingNote:
        booking_note = await self._get_note_for_update(note_id)
        if booking_note.deleted_at:
            return booking_note

        booking_note.deleted_at = now_utc()
        booking = await self._get_booking_for_update(booking_note.booking_id)
        await self._refresh_booking_note_summaries(booking)
        self._record_history(
            booking,
            action="client_message_deleted" if booking_note.visible_to_client else "admin_note_deleted",
            from_status=booking.status,
            to_status=booking.status,
            actor_type="admin",
            actor_telegram_id=actor_telegram_id,
            note=booking_note.text[:200],
            visible_to_client=booking_note.visible_to_client,
        )
        await self.session.flush()
        return booking_note

    async def get_booking_notes(self, booking_id: int, include_deleted: bool = False) -> list[BookingNote]:
        conditions = [BookingNote.booking_id == booking_id]
        if not include_deleted:
            conditions.append(BookingNote.deleted_at.is_(None))
        result = await self.session.execute(
            select(BookingNote)
            .where(*conditions)
            .order_by(BookingNote.created_at.desc(), BookingNote.id.desc())
        )
        return list(result.scalars().all())

    async def get_status_history(self, booking_id: int, limit: int = 20) -> list[BookingStatusHistory]:
        result = await self.session.execute(
            select(BookingStatusHistory)
            .where(BookingStatusHistory.booking_id == booking_id)
            .order_by(BookingStatusHistory.created_at.desc(), BookingStatusHistory.id.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def _get_booking_for_update(self, booking_id: int) -> Booking:
        result = await self.session.execute(
            select(Booking)
            .where(Booking.id == booking_id)
            .options(selectinload(Booking.venue), selectinload(Booking.event_type))
        )
        booking = result.scalar_one_or_none()
        if not booking:
            raise ValueError("Booking not found.")
        return booking

    async def _get_note_for_update(self, note_id: int) -> BookingNote:
        note = await self.session.get(BookingNote, note_id)
        if not note:
            raise ValueError("Note not found.")
        return note

    async def _refresh_booking_note_summaries(self, booking: Booking) -> None:
        result = await self.session.execute(
            select(BookingNote)
            .where(BookingNote.booking_id == booking.id, BookingNote.deleted_at.is_(None))
            .order_by(BookingNote.created_at.asc(), BookingNote.id.asc())
        )
        notes = result.scalars().all()
        admin_notes = []
        client_notes = []
        for note in notes:
            formatted = self._format_note_summary(note)
            if note.visible_to_client:
                client_notes.append(formatted)
            else:
                admin_notes.append(formatted)
        booking.admin_notes = "\n".join(admin_notes) or None
        booking.client_visible_notes = "\n".join(client_notes) or None

    def _record_history(
        self,
        booking: Booking,
        action: str,
        from_status: str | BookingStatus | None,
        to_status: str | BookingStatus | None,
        actor_type: str,
        actor_telegram_id: int | None = None,
        note: str | None = None,
        visible_to_client: bool = False,
    ) -> None:
        self.session.add(
            BookingStatusHistory(
                booking_id=booking.id,
                from_status=self._status_value(from_status),
                to_status=self._status_value(to_status),
                action=action,
                actor_type=actor_type,
                actor_telegram_id=actor_telegram_id,
                note=note,
                visible_to_client=visible_to_client,
            )
        )

    @staticmethod
    def _status_value(status: str | BookingStatus | None) -> str | None:
        if status is None:
            return None
        if isinstance(status, BookingStatus):
            return status.value
        return str(status)

    @staticmethod
    def _clean_note(note: str) -> str:
        cleaned = (note or "").strip()
        if len(cleaned) < 2:
            raise ValueError("Note is too short.")
        if len(cleaned) > 1500:
            raise ValueError("Note is too long.")
        return cleaned

    @staticmethod
    def _clean_optional_reason(reason: str | None) -> str | None:
        cleaned = (reason or "").strip()
        if not cleaned:
            return None
        if len(cleaned) > 500:
            raise ValueError("Reason is too long.")
        return cleaned

    @staticmethod
    def _clean_money_amount(amount: int | None) -> int | None:
        if amount is None:
            return None
        if amount <= 0:
            raise ValueError("Amount must be greater than zero.")
        if amount > 1_000_000_000:
            raise ValueError("Amount is too large.")
        return amount

    @staticmethod
    def _format_note_summary(note: BookingNote) -> str:
        created_at = note.created_at or now_utc()
        actor_text = f"admin:{note.author_admin_telegram_id}" if note.author_admin_telegram_id else "admin"
        edited = " (edited)" if note.edited_at else ""
        return f"#{note.id} [{created_at.strftime('%Y-%m-%d %H:%M')}] {actor_text}{edited}: {note.text}"

    @staticmethod
    def _append_note(existing: str | None, note: str, actor_telegram_id: int | None = None) -> str:
        actor_text = f"admin:{actor_telegram_id}" if actor_telegram_id else "admin"
        stamped_note = f"[{now_utc().strftime('%Y-%m-%d %H:%M')}] {actor_text}: {note}"
        return f"{existing}\n{stamped_note}" if existing else stamped_note
