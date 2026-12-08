import pytest
from datetime import datetime, date
from src.repositories.booking import BookingRepository
from src.db.models import Booking, BookingNote, BookingStatusHistory
from src.db.enums import BookingStatus

@pytest.mark.asyncio
async def test_booking_repository_availability(session, sample_venue, sample_user, sample_event_type):
    repo = BookingRepository(session)
    
    # Create a booking
    event_date = date(2025, 10, 25)
    booking = Booking(
        venue_id=sample_venue.id,
        client_telegram_id=sample_user.telegram_id,
        date=event_date,
        status=BookingStatus.HELD,
        guest_count=100,
        client_name="Test",
        client_phone="123",
        event_type_id=sample_event_type.id,
    )
    # Booking model has 'date' field, not 'event_date'
    
    session.add(booking)
    await session.commit()
    
    # Test get_booked_day_numbers
    booked_days = await repo.get_booked_day_numbers(sample_venue.id, 2025, 10)
    assert 25 in booked_days
    assert len(booked_days) == 1
    
    # Test get_booking_by_date
    fetched_booking = await repo.get_booking_by_date(sample_venue.id, event_date)
    assert fetched_booking is not None
    assert fetched_booking.id == booking.id


@pytest.mark.asyncio
async def test_get_user_booking_detail_enforces_owner_and_loads_detail(session, sample_venue, sample_user, sample_event_type):
    repo = BookingRepository(session)
    booking = Booking(
        venue_id=sample_venue.id,
        client_telegram_id=sample_user.telegram_id,
        date=date(2026, 1, 15),
        status=BookingStatus.DEPOSIT_PENDING,
        guest_count=120,
        client_name="Detail Client",
        client_phone="+998901234567",
        event_type_id=sample_event_type.id,
    )
    session.add(booking)
    await session.flush()
    session.add(
        BookingNote(
            booking_id=booking.id,
            author_admin_telegram_id=999,
            text="Manager visible message",
            visible_to_client=True,
        )
    )
    session.add(
        BookingStatusHistory(
            booking_id=booking.id,
            action="deposit_requested",
            actor_type="admin",
            to_status=BookingStatus.DEPOSIT_PENDING,
            visible_to_client=True,
        )
    )
    await session.commit()

    detail = await repo.get_user_booking_detail(sample_user.telegram_id, booking.id)
    wrong_user_detail = await repo.get_user_booking_detail(999999, booking.id)

    assert detail is not None
    assert detail.venue.name == sample_venue.name
    assert detail.event_type.name == sample_event_type.name
    assert detail.booking_notes[0].text == "Manager visible message"
    assert detail.status_history[0].action == "deposit_requested"
    assert wrong_user_detail is None


def _make_booking(venue_id, event_type_id, day, status, **overrides):
    return Booking(
        venue_id=venue_id,
        event_type_id=event_type_id,
        date=day,
        status=status,
        guest_count=100,
        client_name=overrides.pop("client_name", "Range Client"),
        client_phone=overrides.pop("client_phone", "+998900000000"),
        **overrides,
    )


@pytest.mark.asyncio
async def test_get_blocked_dates_in_range_only_returns_active_in_window(
    session, sample_venue, sample_event_type
):
    repo = BookingRepository(session)
    session.add_all(
        [
            # inside the window, active -> returned
            _make_booking(sample_venue.id, sample_event_type.id, date(2026, 3, 10), BookingStatus.HELD),
            _make_booking(sample_venue.id, sample_event_type.id, date(2026, 3, 20), BookingStatus.BOOKED),
            # inside the window but no longer blocking -> excluded
            _make_booking(sample_venue.id, sample_event_type.id, date(2026, 3, 15), BookingStatus.CANCELLED),
            _make_booking(sample_venue.id, sample_event_type.id, date(2026, 3, 16), BookingStatus.EXPIRED),
            # active but outside the window -> excluded
            _make_booking(sample_venue.id, sample_event_type.id, date(2026, 4, 5), BookingStatus.BOOKED),
        ]
    )
    await session.commit()

    blocked = await repo.get_blocked_dates_in_range(
        sample_venue.id, date(2026, 3, 1), date(2026, 3, 31)
    )

    assert blocked == [date(2026, 3, 10), date(2026, 3, 20)]


@pytest.mark.asyncio
async def test_search_admin_bookings_filters_and_reports_total(
    session, sample_venue, sample_event_type
):
    repo = BookingRepository(session)
    session.add_all(
        [
            _make_booking(
                sample_venue.id, sample_event_type.id, date(2026, 5, 1),
                BookingStatus.BOOKED, client_name="Alisher Karimov", client_phone="+998901111111",
            ),
            _make_booking(
                sample_venue.id, sample_event_type.id, date(2026, 5, 2),
                BookingStatus.HELD, client_name="Bekzod Tursunov", client_phone="+998902222222",
            ),
            _make_booking(
                sample_venue.id, sample_event_type.id, date(2026, 6, 1),
                BookingStatus.BOOKED, client_name="Dilshod Alisherov", client_phone="+998903333333",
            ),
        ]
    )
    await session.commit()

    by_status, status_total = await repo.search_admin_bookings(statuses=[BookingStatus.BOOKED])
    by_range, _ = await repo.search_admin_bookings(
        date_from=date(2026, 5, 1), date_to=date(2026, 5, 31)
    )
    by_name, _ = await repo.search_admin_bookings(query="alisher")
    by_phone, _ = await repo.search_admin_bookings(query="902222222")
    page_one, paged_total = await repo.search_admin_bookings(limit=2)

    assert status_total == 2
    assert {b.client_name for b in by_status} == {"Alisher Karimov", "Dilshod Alisherov"}
    assert len(by_range) == 2
    # substring match, case-insensitive, across both name and phone
    assert {b.client_name for b in by_name} == {"Alisher Karimov", "Dilshod Alisherov"}
    assert [b.client_name for b in by_phone] == ["Bekzod Tursunov"]
    # total reflects all matches, not just the returned page
    assert len(page_one) == 2 and paged_total == 3
