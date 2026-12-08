"""Postgres-backed tests for the real double-booking guard.

The unit suite runs on SQLite, which silently ignores the partial unique index
`uq_bookings_active_venue_date`. That index is the only thing preventing two
clients from confirming the same venue and date at the same instant, so it gets
its own tests against a real Postgres.

Run with a database URL pointing at a disposable Postgres:

    docker run -d --name ntx_test_pg -e POSTGRES_PASSWORD=testpass \\
        -e POSTGRES_DB=norintoyxona_test -p 55432:5432 postgres:15-alpine
    DATABASE_URL=postgresql+asyncpg://postgres:testpass@localhost:55432/norintoyxona_test \\
        .venv/bin/python -m alembic upgrade head
    TEST_PG_URL=postgresql+asyncpg://postgres:testpass@localhost:55432/norintoyxona_test \\
        .venv/bin/python -m pytest tests/integration -v

Skipped entirely when TEST_PG_URL is unset, so the normal suite stays fast.
"""

import asyncio
import datetime
import os

import pytest
import pytest_asyncio
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.db.enums import ACTIVE_BOOKING_STATUSES, BookingStatus
from src.db.models import Booking, EventType, Venue
from src.services.booking_service import (
    BookingConflictError,
    BookingRequest,
    BookingService,
)

TEST_PG_URL = os.getenv("TEST_PG_URL")

pytestmark = pytest.mark.skipif(
    not TEST_PG_URL,
    reason="Set TEST_PG_URL to a migrated Postgres database to run concurrency tests.",
)


@pytest_asyncio.fixture
async def engine():
    engine = create_async_engine(TEST_PG_URL, echo=False)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def session_maker(engine):
    return async_sessionmaker(engine, expire_on_commit=False)


@pytest_asyncio.fixture
async def fixtures(session_maker):
    """A dedicated venue + event type, and a date far enough out to be unique.

    Cleanup is scoped to this venue only. A blanket `delete(Booking)` would
    wipe real data the moment someone pointed TEST_PG_URL at a database that
    mattered.
    """
    async with session_maker() as session:
        venue = await session.scalar(select(Venue).where(Venue.name == "PG Race Venue"))
        if not venue:
            venue = Venue(name="PG Race Venue", capacity=300, deposit_deadline_hours=24)
            session.add(venue)
        event_type = await session.scalar(
            select(EventType).where(EventType.name == "PG Race Event")
        )
        if not event_type:
            event_type = EventType(name="PG Race Event")
            session.add(event_type)
        await session.commit()

        await session.execute(delete(Booking).where(Booking.venue_id == venue.id))
        await session.commit()

        target_date = datetime.date.today() + datetime.timedelta(days=90)
        yield venue.id, event_type.id, target_date

        await session.execute(delete(Booking).where(Booking.venue_id == venue.id))
        await session.commit()


def _request(venue_id, event_type_id, date, telegram_id) -> BookingRequest:
    return BookingRequest(
        venue_id=venue_id,
        event_type_id=event_type_id,
        date=date,
        client_name=f"Client {telegram_id}",
        client_phone="+998901112233",
        guest_count=200,
        client_telegram_id=telegram_id,
    )


def _raw_active_booking(venue_id, event_type_id, date, telegram_id, status=BookingStatus.HELD):
    """A booking row built directly, bypassing BookingService's own checks.

    This is exactly the state a lost race produces: the service checked
    availability, found the date free, and is now inserting — but another
    transaction committed first.
    """
    return Booking(
        venue_id=venue_id,
        event_type_id=event_type_id,
        date=date,
        status=status,
        client_name=f"Client {telegram_id}",
        client_phone="+998901112233",
        guest_count=200,
        client_telegram_id=telegram_id,
    )


async def test_index_rejects_a_second_active_booking(session_maker, fixtures):
    """The database refuses two active rows for the same venue and date.

    `create_soft_hold` re-checks availability, so this bypasses it deliberately.
    The point is that the invariant holds even when the application check has
    already passed — which is the only situation that matters in a race.
    """
    venue_id, event_type_id, date = fixtures

    async with session_maker() as session:
        session.add(_raw_active_booking(venue_id, event_type_id, date, 1001))
        await session.commit()

    async with session_maker() as session:
        session.add(_raw_active_booking(venue_id, event_type_id, date, 1002))
        with pytest.raises(IntegrityError) as exc_info:
            await asyncio.wait_for(session.commit(), timeout=10)

        assert "uq_bookings_active_venue_date" in str(exc_info.value.orig)
        await session.rollback()


@pytest.mark.parametrize(
    "inactive_status",
    [BookingStatus.CANCELLED, BookingStatus.DECLINED, BookingStatus.EXPIRED],
)
async def test_index_ignores_inactive_bookings(session_maker, fixtures, inactive_status):
    """The index is partial — only active statuses reserve a date.

    Without this, a cancelled booking would poison its date forever.
    """
    venue_id, event_type_id, date = fixtures

    async with session_maker() as session:
        session.add(
            _raw_active_booking(venue_id, event_type_id, date, 1001, status=inactive_status)
        )
        await session.commit()

        # A new active booking on the same date is fine.
        session.add(_raw_active_booking(venue_id, event_type_id, date, 1002))
        await session.commit()

        rows = list(
            await session.scalars(
                select(Booking).where(Booking.venue_id == venue_id, Booking.date == date)
            )
        )

    assert len(rows) == 2


async def test_truly_concurrent_holds_leave_exactly_one_winner(session_maker, fixtures):
    """Fire both at once and assert the invariant regardless of who wins."""
    venue_id, event_type_id, date = fixtures

    async def attempt(telegram_id: int) -> str:
        async with session_maker() as session:
            service = BookingService(session)
            try:
                await service.create_soft_hold(
                    _request(venue_id, event_type_id, date, telegram_id)
                )
                await session.commit()
                return "created"
            except (BookingConflictError, IntegrityError):
                await session.rollback()
                return "rejected"

    results = await asyncio.wait_for(
        asyncio.gather(*(attempt(2000 + i) for i in range(5))), timeout=30
    )

    assert results.count("created") == 1
    assert results.count("rejected") == 4

    async with session_maker() as session:
        rows = list(
            await session.scalars(
                select(Booking).where(
                    Booking.venue_id == venue_id,
                    Booking.date == date,
                    Booking.status.in_(ACTIVE_BOOKING_STATUSES),
                )
            )
        )
    assert len(rows) == 1


async def test_cancelled_booking_frees_the_date(session_maker, fixtures):
    """The index is partial: only active statuses block, so a cancel re-opens."""
    venue_id, event_type_id, date = fixtures

    async with session_maker() as session:
        service = BookingService(session)
        booking = await service.create_soft_hold(
            _request(venue_id, event_type_id, date, 3001)
        )
        await session.commit()

        await service.cancel(booking.id, reason="Client changed plans", actor_telegram_id=9)
        await session.commit()

        assert await service.is_date_available(venue_id, date)

        replacement = await service.create_soft_hold(
            _request(venue_id, event_type_id, date, 3002)
        )
        await session.commit()

    assert replacement.id != booking.id
    assert BookingStatus(replacement.status) == BookingStatus.HELD
