"""Waitlist domain tests.

The rules that matter: you cannot wait for a date that is free, you cannot
join twice, you are told exactly once when the date opens up, and joining the
list gives you no claim on the date.
"""

import datetime

import pytest

from src.db.enums import BookingStatus, WaitlistStatus
from src.db.models import Booking, WaitlistEntry
from src.services.booking_service import BookingRequest, BookingService, now_utc
from src.services.waitlist_service import (
    DateIsFreeError,
    WaitlistError,
    WaitlistService,
)

CLIENT_A = 111111
CLIENT_B = 222222


def future(days: int) -> datetime.date:
    return datetime.date.today() + datetime.timedelta(days=days)


async def _block_date(session, venue, event_type, day, status=BookingStatus.BOOKED, **kw):
    booking = Booking(
        venue_id=venue.id,
        event_type_id=event_type.id,
        date=day,
        status=status,
        client_name="Blocking Client",
        client_phone="+998900000000",
        **kw,
    )
    session.add(booking)
    await session.commit()
    return booking


# ---------------------------------------------------------------------------
# Joining
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_join_a_taken_date(session, sample_venue, sample_event_type):
    day = future(40)
    await _block_date(session, sample_venue, sample_event_type, day)
    service = WaitlistService(session)

    entry = await service.join(
        venue_id=sample_venue.id,
        date=day,
        client_telegram_id=CLIENT_A,
        client_name="Aziza",
        client_phone="+998901112233",
        guest_count=200,
    )
    await session.commit()

    assert WaitlistStatus(entry.status) == WaitlistStatus.ACTIVE
    assert entry.date == day
    assert entry.notified_at is None


@pytest.mark.asyncio
async def test_cannot_wait_for_a_free_date(session, sample_venue):
    """Nothing to wait for — the client should just book it."""
    service = WaitlistService(session)

    with pytest.raises(DateIsFreeError):
        await service.join(sample_venue.id, future(41), CLIENT_A)


@pytest.mark.asyncio
async def test_cannot_wait_for_a_past_date(session, sample_venue, sample_event_type):
    day = datetime.date.today() - datetime.timedelta(days=1)
    await _block_date(session, sample_venue, sample_event_type, day)
    service = WaitlistService(session)

    with pytest.raises(WaitlistError):
        await service.join(sample_venue.id, day, CLIENT_A)


@pytest.mark.asyncio
async def test_joining_twice_returns_the_same_entry(
    session, sample_venue, sample_event_type
):
    """Tapping the button again means "am I on the list?", not "add me twice"."""
    day = future(42)
    await _block_date(session, sample_venue, sample_event_type, day)
    service = WaitlistService(session)

    first = await service.join(sample_venue.id, day, CLIENT_A)
    await session.commit()
    second = await service.join(sample_venue.id, day, CLIENT_A)
    await session.commit()

    assert first.id == second.id
    assert len(await service.list_for_client(CLIENT_A)) == 1


@pytest.mark.asyncio
async def test_a_lapsed_hold_counts_as_free(session, sample_venue, sample_event_type):
    """Consistency with availability: a lapsed hold does not block."""
    day = future(43)
    await _block_date(
        session, sample_venue, sample_event_type, day,
        status=BookingStatus.HELD,
        hold_expires_at=now_utc() - datetime.timedelta(hours=1),
    )
    service = WaitlistService(session)

    with pytest.raises(DateIsFreeError):
        await service.join(sample_venue.id, day, CLIENT_A)


# ---------------------------------------------------------------------------
# Leaving
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_leave_removes_the_client_from_the_list(
    session, sample_venue, sample_event_type
):
    day = future(44)
    await _block_date(session, sample_venue, sample_event_type, day)
    service = WaitlistService(session)
    entry = await service.join(sample_venue.id, day, CLIENT_A)
    await session.commit()

    await service.leave(entry.id, CLIENT_A)
    await session.commit()

    assert WaitlistStatus(entry.status) == WaitlistStatus.CANCELLED
    assert await service.list_for_client(CLIENT_A) == []


@pytest.mark.asyncio
async def test_cannot_leave_someone_elses_entry(
    session, sample_venue, sample_event_type
):
    day = future(45)
    await _block_date(session, sample_venue, sample_event_type, day)
    service = WaitlistService(session)
    entry = await service.join(sample_venue.id, day, CLIENT_A)
    await session.commit()

    with pytest.raises(WaitlistError):
        await service.leave(entry.id, CLIENT_B)


@pytest.mark.asyncio
async def test_leaving_frees_the_slot_to_rejoin(session, sample_venue, sample_event_type):
    """Cancelling must not trip the unique index on a later re-join."""
    day = future(46)
    await _block_date(session, sample_venue, sample_event_type, day)
    service = WaitlistService(session)

    first = await service.join(sample_venue.id, day, CLIENT_A)
    await session.commit()
    await service.leave(first.id, CLIENT_A)
    await session.commit()
    second = await service.join(sample_venue.id, day, CLIENT_A)
    await session.commit()

    assert second.id != first.id
    assert WaitlistStatus(second.status) == WaitlistStatus.ACTIVE


# ---------------------------------------------------------------------------
# The sweep
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_freed_date_is_picked_up_for_everyone_waiting(
    session, sample_venue, sample_event_type
):
    day = future(47)
    booking = await _block_date(session, sample_venue, sample_event_type, day)
    service = WaitlistService(session)
    await service.join(sample_venue.id, day, CLIENT_A)
    await service.join(sample_venue.id, day, CLIENT_B)
    await session.commit()

    # Nothing to tell anyone while the date is still taken.
    assert await service.find_entries_for_freed_dates() == []

    await BookingService(session).cancel(booking.id, reason="Bekor qilindi", actor_telegram_id=9)
    await session.commit()

    freed = await service.find_entries_for_freed_dates()

    # Everyone waiting is told at once; first to book wins.
    assert {e.client_telegram_id for e in freed} == {CLIENT_A, CLIENT_B}


@pytest.mark.asyncio
async def test_each_entry_is_notified_only_once(
    session, sample_venue, sample_event_type
):
    """A date that frees, refills and frees again must not re-spam."""
    day = future(48)
    booking = await _block_date(session, sample_venue, sample_event_type, day)
    service = WaitlistService(session)
    await service.join(sample_venue.id, day, CLIENT_A)
    await session.commit()

    await BookingService(session).cancel(booking.id, reason="Bekor", actor_telegram_id=9)
    await session.commit()

    first_sweep = await service.find_entries_for_freed_dates()
    for entry in first_sweep:
        await service.mark_notified(entry)
    await session.commit()

    second_sweep = await service.find_entries_for_freed_dates()

    assert len(first_sweep) == 1
    assert second_sweep == []
    assert WaitlistStatus(first_sweep[0].status) == WaitlistStatus.NOTIFIED
    assert first_sweep[0].notified_at is not None


@pytest.mark.asyncio
async def test_declined_and_expired_bookings_also_free_the_date(
    session, sample_venue, sample_event_type
):
    """The sweep is status-driven, so every release path works the same."""
    day = future(49)
    booking = await _block_date(
        session, sample_venue, sample_event_type, day, status=BookingStatus.HELD,
        hold_expires_at=now_utc() + datetime.timedelta(hours=5),
    )
    service = WaitlistService(session)
    await service.join(sample_venue.id, day, CLIENT_A)
    await session.commit()

    await BookingService(session).decline(booking.id, reason="Rad etildi", actor_telegram_id=9)
    await session.commit()

    assert len(await service.find_entries_for_freed_dates()) == 1


@pytest.mark.asyncio
async def test_rescheduling_away_frees_the_old_date(
    session, sample_venue, sample_event_type
):
    """The path most easily missed by per-transition hooks."""
    old_day = future(50)
    new_day = future(51)
    booking = await _block_date(session, sample_venue, sample_event_type, old_day)
    service = WaitlistService(session)
    await service.join(sample_venue.id, old_day, CLIENT_A)
    await session.commit()

    await BookingService(session).reschedule(booking.id, new_date=new_day, actor_telegram_id=9)
    await session.commit()

    freed = await service.find_entries_for_freed_dates()

    assert [e.client_telegram_id for e in freed] == [CLIENT_A]


@pytest.mark.asyncio
async def test_past_entries_are_expired_not_notified(
    session, sample_venue, sample_event_type
):
    day = future(52)
    await _block_date(session, sample_venue, sample_event_type, day)
    service = WaitlistService(session)
    entry = await service.join(sample_venue.id, day, CLIENT_A)
    await session.commit()

    # The event date passes without the booking ever being released.
    entry.date = datetime.date.today() - datetime.timedelta(days=1)
    await session.commit()

    expired = await service.expire_past_entries()
    await session.commit()

    assert expired == 1
    assert WaitlistStatus(entry.status) == WaitlistStatus.EXPIRED
    assert await service.find_entries_for_freed_dates() == []


# ---------------------------------------------------------------------------
# Conversion
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_booking_the_awaited_date_closes_only_your_own_entry(
    session, sample_venue, sample_event_type
):
    """Others keep waiting: this is still a hold and may itself lapse."""
    day = future(53)
    booking = await _block_date(session, sample_venue, sample_event_type, day)
    service = WaitlistService(session)
    await service.join(sample_venue.id, day, CLIENT_A)
    await service.join(sample_venue.id, day, CLIENT_B)
    await session.commit()

    await BookingService(session).cancel(booking.id, reason="Bekor", actor_telegram_id=9)
    await session.commit()

    await BookingService(session).create_soft_hold(
        BookingRequest(
            venue_id=sample_venue.id,
            event_type_id=sample_event_type.id,
            date=day,
            client_name="Aziza",
            client_phone="+998901112233",
            guest_count=200,
            client_telegram_id=CLIENT_A,
        )
    )
    await session.commit()

    a_entries = await service.list_for_client(CLIENT_A)
    b_entries = await service.list_for_client(CLIENT_B)

    assert a_entries == []
    assert len(b_entries) == 1


@pytest.mark.asyncio
async def test_waitlist_confers_no_claim_on_the_date(
    session, sample_venue, sample_event_type
):
    """Being on the list does not reserve anything — anyone may book it."""
    day = future(54)
    booking = await _block_date(session, sample_venue, sample_event_type, day)
    service = WaitlistService(session)
    await service.join(sample_venue.id, day, CLIENT_A)
    await session.commit()

    await BookingService(session).cancel(booking.id, reason="Bekor", actor_telegram_id=9)
    await session.commit()

    # A complete stranger books it first.
    stranger = await BookingService(session).create_soft_hold(
        BookingRequest(
            venue_id=sample_venue.id,
            event_type_id=sample_event_type.id,
            date=day,
            client_name="Stranger",
            client_phone="+998909999999",
            guest_count=100,
            client_telegram_id=999999,
        )
    )
    await session.commit()

    assert stranger.id is not None
    # CLIENT_A is still listed but the date is taken again, so no new sweep hit.
    assert await service.find_entries_for_freed_dates() == []


# ---------------------------------------------------------------------------
# Admin views
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_admin_sees_who_is_waiting_oldest_first(
    session, sample_venue, sample_event_type
):
    day = future(55)
    await _block_date(session, sample_venue, sample_event_type, day)
    service = WaitlistService(session)
    await service.join(sample_venue.id, day, CLIENT_A, client_name="First")
    await session.commit()
    await service.join(sample_venue.id, day, CLIENT_B, client_name="Second")
    await session.commit()

    waiting = await service.list_for_date(sample_venue.id, day)
    counts = await service.count_for_dates(sample_venue.id, [day, future(56)])

    assert [e.client_name for e in waiting] == ["First", "Second"]
    assert counts == {day: 2}
