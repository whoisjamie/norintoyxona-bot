import datetime

import pytest
from sqlalchemy import select

from src.db.enums import BookingStatus, DepositMethod
from src.db.models import Booking, BookingNote, BookingStatusHistory
from src.repositories.booking import BookingRepository
from src.services.booking_service import (
    BookingConflictError,
    BookingRequest,
    BookingService,
    InvalidBookingTransitionError,
    now_utc,
)


@pytest.mark.asyncio
async def test_create_soft_hold_blocks_date(session, sample_venue, sample_event_type):
    service = BookingService(session)
    event_date = datetime.date.today() + datetime.timedelta(days=30)

    booking = await service.create_soft_hold(
        BookingRequest(
            venue_id=sample_venue.id,
            event_type_id=sample_event_type.id,
            date=event_date,
            client_name="Test Client",
            client_phone="+998901234567",
            guest_count=150,
            client_telegram_id=555,
        )
    )
    await session.commit()

    assert booking.status == BookingStatus.HELD
    assert booking.hold_expires_at is not None
    assert not await service.is_date_available(sample_venue.id, event_date)

    history = await service.get_status_history(booking.id)
    assert history[-1].action == "created_hold"
    assert history[-1].to_status == BookingStatus.HELD


@pytest.mark.asyncio
async def test_create_soft_hold_rejects_active_conflict(session, sample_venue, sample_event_type):
    service = BookingService(session)
    event_date = datetime.date.today() + datetime.timedelta(days=31)
    request = BookingRequest(
        venue_id=sample_venue.id,
        event_type_id=sample_event_type.id,
        date=event_date,
        client_name="Test Client",
        client_phone="+998901234567",
        guest_count=150,
        client_telegram_id=555,
    )

    await service.create_soft_hold(request)
    await session.commit()

    with pytest.raises(BookingConflictError):
        await service.create_soft_hold(request)


@pytest.mark.asyncio
async def test_expire_stale_holds_releases_date(session, sample_venue, sample_event_type):
    service = BookingService(session)
    event_date = datetime.date.today() + datetime.timedelta(days=32)
    booking = await service.create_soft_hold(
        BookingRequest(
            venue_id=sample_venue.id,
            event_type_id=sample_event_type.id,
            date=event_date,
            client_name="Test Client",
            client_phone="+998901234567",
            guest_count=150,
            client_telegram_id=555,
        )
    )
    booking.hold_expires_at = now_utc() - datetime.timedelta(minutes=1)
    await session.commit()

    expired_count = await service.expire_stale_holds()
    await session.commit()

    assert expired_count == 1
    assert booking.status == BookingStatus.EXPIRED
    assert await service.is_date_available(sample_venue.id, event_date)


@pytest.mark.asyncio
async def test_client_cancellation_request_preserves_previous_status(session, sample_venue, sample_event_type):
    service = BookingService(session)
    event_date = datetime.date.today() + datetime.timedelta(days=33)
    booking = await service.create_soft_hold(
        BookingRequest(
            venue_id=sample_venue.id,
            event_type_id=sample_event_type.id,
            date=event_date,
            client_name="Test Client",
            client_phone="+998901234567",
            guest_count=150,
            client_telegram_id=555,
        )
    )
    await service.request_deposit(booking.id)
    await session.commit()

    await service.request_cancellation(booking.id, client_telegram_id=555, reason="Plans changed")
    await session.commit()

    assert booking.status == BookingStatus.CANCELLATION_REQUESTED
    assert booking.cancellation_request_reason == "Plans changed"
    assert booking.cancellation_requested_from_status == BookingStatus.DEPOSIT_PENDING
    assert not await service.is_date_available(sample_venue.id, event_date)

    await service.reject_cancellation(booking.id)
    await session.commit()

    assert booking.status == BookingStatus.DEPOSIT_PENDING
    assert booking.cancellation_rejected_at is not None

    actions = [row.action for row in await service.get_status_history(booking.id)]
    assert "cancellation_requested" in actions
    assert "cancellation_rejected" in actions


@pytest.mark.asyncio
async def test_submit_deposit_proof_stores_paid_amount(session, sample_venue, sample_event_type):
    service = BookingService(session)
    event_date = datetime.date.today() + datetime.timedelta(days=42)
    booking = await service.create_soft_hold(
        BookingRequest(
            venue_id=sample_venue.id,
            event_type_id=sample_event_type.id,
            date=event_date,
            client_name="Test Client",
            client_phone="+998901234567",
            guest_count=150,
            client_telegram_id=555,
        )
    )
    await service.request_deposit(booking.id)
    await session.commit()

    await service.submit_deposit_proof(
        booking.id,
        file_id="telegram-photo-file-id",
        method=DepositMethod.TRANSFER,
        paid_amount=750000,
    )
    await session.commit()

    assert booking.deposit_paid_amount == 750000
    assert booking.deposit_proof_file_id == "telegram-photo-file-id"
    assert booking.status == BookingStatus.DEPOSIT_SUBMITTED
    history = await service.get_status_history(booking.id)
    assert "paid amount: 750000" in history[0].note


@pytest.mark.asyncio
async def test_submit_deposit_proof_rejects_invalid_paid_amount(session, sample_venue, sample_event_type):
    service = BookingService(session)
    event_date = datetime.date.today() + datetime.timedelta(days=43)
    booking = await service.create_soft_hold(
        BookingRequest(
            venue_id=sample_venue.id,
            event_type_id=sample_event_type.id,
            date=event_date,
            client_name="Test Client",
            client_phone="+998901234567",
            guest_count=150,
            client_telegram_id=555,
        )
    )
    await service.request_deposit(booking.id)
    await session.commit()

    with pytest.raises(ValueError):
        await service.submit_deposit_proof(booking.id, "file-id", paid_amount=0)


@pytest.mark.asyncio
async def test_client_cancellation_request_rejects_long_reason(session, sample_venue, sample_event_type):
    service = BookingService(session)
    event_date = datetime.date.today() + datetime.timedelta(days=41)
    booking = await service.create_soft_hold(
        BookingRequest(
            venue_id=sample_venue.id,
            event_type_id=sample_event_type.id,
            date=event_date,
            client_name="Test Client",
            client_phone="+998901234567",
            guest_count=150,
            client_telegram_id=555,
        )
    )
    await session.commit()

    with pytest.raises(ValueError):
        await service.request_cancellation(booking.id, client_telegram_id=555, reason="x" * 501)


@pytest.mark.asyncio
async def test_client_cancellation_request_rejects_wrong_owner(session, sample_venue, sample_event_type):
    service = BookingService(session)
    event_date = datetime.date.today() + datetime.timedelta(days=34)
    booking = await service.create_soft_hold(
        BookingRequest(
            venue_id=sample_venue.id,
            event_type_id=sample_event_type.id,
            date=event_date,
            client_name="Test Client",
            client_phone="+998901234567",
            guest_count=150,
            client_telegram_id=555,
        )
    )
    await session.commit()

    with pytest.raises(InvalidBookingTransitionError):
        await service.request_cancellation(booking.id, client_telegram_id=777)


@pytest.mark.asyncio
async def test_cancel_releases_active_date(session, sample_venue, sample_event_type):
    service = BookingService(session)
    event_date = datetime.date.today() + datetime.timedelta(days=35)
    booking = await service.create_soft_hold(
        BookingRequest(
            venue_id=sample_venue.id,
            event_type_id=sample_event_type.id,
            date=event_date,
            client_name="Test Client",
            client_phone="+998901234567",
            guest_count=150,
            client_telegram_id=555,
        )
    )
    await session.commit()

    await service.cancel(booking.id, reason="Client cancelled")
    await session.commit()

    assert booking.status == BookingStatus.CANCELLED
    assert booking.cancelled_at is not None
    assert await service.is_date_available(sample_venue.id, event_date)


@pytest.mark.asyncio
async def test_reschedule_checks_conflicts(session, sample_venue, sample_event_type):
    service = BookingService(session)
    first_date = datetime.date.today() + datetime.timedelta(days=36)
    second_date = datetime.date.today() + datetime.timedelta(days=37)
    first = await service.create_soft_hold(
        BookingRequest(
            venue_id=sample_venue.id,
            event_type_id=sample_event_type.id,
            date=first_date,
            client_name="First Client",
            client_phone="+998901234567",
            guest_count=150,
            client_telegram_id=555,
        )
    )
    await service.create_soft_hold(
        BookingRequest(
            venue_id=sample_venue.id,
            event_type_id=sample_event_type.id,
            date=second_date,
            client_name="Second Client",
            client_phone="+998901234568",
            guest_count=160,
            client_telegram_id=556,
        )
    )
    await session.commit()

    with pytest.raises(BookingConflictError):
        await service.reschedule(first.id, second_date)

    await service.reschedule(first.id, datetime.date.today() + datetime.timedelta(days=38), reason="Admin change")
    await session.commit()

    assert first.rescheduled_from_date == first_date
    assert first.date == datetime.date.today() + datetime.timedelta(days=38)
    assert first.rescheduled_at is not None
    assert first.reschedule_reason == "Admin change"

    history = await service.get_status_history(first.id)
    assert history[0].action == "rescheduled"
    assert f"{first_date.isoformat()} -> {first.date.isoformat()}" in history[0].note

    with pytest.raises(ValueError):
        await service.reschedule(
            first.id,
            datetime.date.today() + datetime.timedelta(days=39),
            reason="x" * 501,
        )


@pytest.mark.asyncio
async def test_admin_and_client_visible_notes_are_recorded(session, sample_venue, sample_event_type):
    service = BookingService(session)
    event_date = datetime.date.today() + datetime.timedelta(days=39)
    booking = await service.create_soft_hold(
        BookingRequest(
            venue_id=sample_venue.id,
            event_type_id=sample_event_type.id,
            date=event_date,
            client_name="Test Client",
            client_phone="+998901234567",
            guest_count=150,
            client_telegram_id=555,
        )
    )
    admin_note = await service.add_admin_note(booking.id, "Private manager context", actor_telegram_id=999)
    client_note = await service.add_client_visible_message(booking.id, "Please bring your passport", actor_telegram_id=999)
    await session.commit()

    assert admin_note.visible_to_client is False
    assert client_note.visible_to_client is True
    assert client_note.sent_to_client_at is not None
    assert "Private manager context" in booking.admin_notes
    assert "Please bring your passport" in booking.client_visible_notes

    result = await session.execute(
        select(BookingStatusHistory)
        .where(BookingStatusHistory.booking_id == booking.id)
        .order_by(BookingStatusHistory.id)
    )
    rows = result.scalars().all()
    assert [row.action for row in rows][-2:] == ["admin_note_added", "client_message_added"]
    assert rows[-2].visible_to_client is False
    assert rows[-1].visible_to_client is True


@pytest.mark.asyncio
async def test_booking_notes_can_be_edited_and_deleted(session, sample_venue, sample_event_type):
    service = BookingService(session)
    event_date = datetime.date.today() + datetime.timedelta(days=40)
    booking = await service.create_soft_hold(
        BookingRequest(
            venue_id=sample_venue.id,
            event_type_id=sample_event_type.id,
            date=event_date,
            client_name="Test Client",
            client_phone="+998901234567",
            guest_count=150,
            client_telegram_id=555,
        )
    )
    note = await service.add_admin_note(booking.id, "Original private note", actor_telegram_id=999)
    await session.commit()

    edited = await service.edit_booking_note(note.id, "Edited private note", actor_telegram_id=999)
    await session.commit()

    assert edited.edited_at is not None
    assert "Edited private note" in booking.admin_notes
    assert "Original private note" not in booking.admin_notes

    deleted = await service.delete_booking_note(note.id, actor_telegram_id=999)
    await session.commit()

    assert deleted.deleted_at is not None
    assert booking.admin_notes is None

    result = await session.execute(select(BookingNote).where(BookingNote.id == note.id))
    assert result.scalar_one().deleted_at is not None


# ---------------------------------------------------------------------------
# Availability reads must not write
# ---------------------------------------------------------------------------

async def _lapsed_hold(session, venue, event_type, day):
    """A hold whose deadline has passed but which the sweeper has not touched."""
    booking = Booking(
        venue_id=venue.id,
        event_type_id=event_type.id,
        date=day,
        status=BookingStatus.HELD,
        client_name="Lapsed Client",
        client_phone="+998900000000",
        hold_expires_at=now_utc() - datetime.timedelta(hours=1),
    )
    session.add(booking)
    await session.commit()
    return booking


@pytest.mark.asyncio
async def test_availability_check_does_not_expire_anything(
    session, sample_venue, sample_event_type
):
    """Rendering a calendar must issue no writes.

    Previously `get_active_booking` swept stale holds, so every availability
    check wrote to the database. A Mini App calendar prefetching a range would
    turn browsing into a stream of pointless updates.
    """
    day = datetime.date.today() + datetime.timedelta(days=30)
    booking = await _lapsed_hold(session, sample_venue, sample_event_type, day)
    service = BookingService(session)

    available = await service.is_date_available(sample_venue.id, day)
    await session.refresh(booking)

    # The lapsed hold no longer blocks...
    assert available is True
    # ...but nothing was written to say so.
    assert BookingStatus(booking.status) == BookingStatus.HELD
    assert booking.expired_at is None


@pytest.mark.asyncio
async def test_lapsed_hold_does_not_block_a_new_booking(
    session, sample_venue, sample_event_type
):
    """The read says free, so the write must succeed — not hit the index."""
    day = datetime.date.today() + datetime.timedelta(days=31)
    stale = await _lapsed_hold(session, sample_venue, sample_event_type, day)
    service = BookingService(session)

    booking = await service.create_soft_hold(
        BookingRequest(
            venue_id=sample_venue.id,
            event_type_id=sample_event_type.id,
            date=day,
            client_name="New Client",
            client_phone="+998911111111",
            guest_count=100,
            client_telegram_id=4242,
        )
    )
    await session.commit()
    await session.refresh(stale)

    assert booking.id != stale.id
    # create_soft_hold expires explicitly, so the unique index stays satisfied.
    assert BookingStatus(stale.status) == BookingStatus.EXPIRED
    assert stale.expired_at is not None


@pytest.mark.asyncio
async def test_live_hold_still_blocks(session, sample_venue, sample_event_type):
    """Only *lapsed* holds stop blocking; a live one must still reserve."""
    day = datetime.date.today() + datetime.timedelta(days=32)
    session.add(
        Booking(
            venue_id=sample_venue.id,
            event_type_id=sample_event_type.id,
            date=day,
            status=BookingStatus.HELD,
            client_name="Live Client",
            client_phone="+998900000000",
            hold_expires_at=now_utc() + datetime.timedelta(hours=5),
        )
    )
    await session.commit()
    service = BookingService(session)

    assert await service.is_date_available(sample_venue.id, day) is False


@pytest.mark.asyncio
async def test_booked_status_blocks_regardless_of_hold_expiry(
    session, sample_venue, sample_event_type
):
    """A confirmed booking has no hold deadline and must never lapse."""
    day = datetime.date.today() + datetime.timedelta(days=33)
    session.add(
        Booking(
            venue_id=sample_venue.id,
            event_type_id=sample_event_type.id,
            date=day,
            status=BookingStatus.BOOKED,
            client_name="Confirmed Client",
            client_phone="+998900000000",
            hold_expires_at=None,
        )
    )
    await session.commit()
    service = BookingService(session)

    assert await service.is_date_available(sample_venue.id, day) is False


@pytest.mark.asyncio
async def test_calendar_range_and_availability_agree_on_lapsed_holds(
    session, sample_venue, sample_event_type
):
    """The repository read and the service read must use the same rule.

    If they disagreed, the calendar would show a date as taken that a booking
    attempt would happily accept, or vice versa.
    """
    day = datetime.date.today() + datetime.timedelta(days=34)
    await _lapsed_hold(session, sample_venue, sample_event_type, day)
    repo = BookingRepository(session)
    service = BookingService(session)

    blocked = await repo.get_blocked_dates_in_range(
        sample_venue.id, day - datetime.timedelta(days=5), day + datetime.timedelta(days=5)
    )
    day_numbers = await repo.get_booked_day_numbers(sample_venue.id, day.year, day.month)

    assert day not in blocked
    assert day.day not in day_numbers
    assert await service.is_date_available(sample_venue.id, day) is True
