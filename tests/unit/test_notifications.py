from __future__ import annotations

import datetime

import pytest

from src.db.enums import AdminRole, BookingStatus
from src.db.models import Admin, Booking
from src.services.notifications import (
    _today_tashkent,
    send_admin_review_reminders,
    send_deposit_proof_review_reminders,
    send_event_reminders,
    send_hold_expiring_reminders,
)


class FakeBot:
    def __init__(self):
        self.messages = []

    async def send_message(self, chat_id, text, reply_markup=None):
        self.messages.append({"chat_id": chat_id, "text": text, "reply_markup": reply_markup})


class ReusedSessionMaker:
    def __init__(self, session):
        self.session = session

    def __call__(self):
        return self

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, exc_type, exc, tb):
        return False


def now_utc() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


async def add_admin(session, user_id: int = 9001, role: str = AdminRole.OWNER) -> Admin:
    admin = Admin(user_id=user_id, role=role)
    session.add(admin)
    await session.flush()
    return admin


def make_booking(
    sample_venue,
    sample_event_type,
    *,
    status: BookingStatus,
    date: datetime.date | None = None,
    client_telegram_id: int | None = 555,
    **extra,
) -> Booking:
    data = {
        "venue_id": sample_venue.id,
        "event_type_id": sample_event_type.id,
        "date": date or (_today_tashkent() + datetime.timedelta(days=20)),
        "status": status,
        "client_name": "Reminder Client",
        "client_phone": "+998901234567",
        "guest_count": 150,
        "client_telegram_id": client_telegram_id,
        "requested_at": now_utc(),
    }
    data.update(extra)
    return Booking(**data)


@pytest.mark.asyncio
async def test_admin_review_reminder_sends_once(session, sample_venue, sample_event_type):
    await add_admin(session)
    booking = make_booking(
        sample_venue,
        sample_event_type,
        status=BookingStatus.HELD,
        requested_at=now_utc() - datetime.timedelta(hours=7),
    )
    session.add(booking)
    await session.commit()

    bot = FakeBot()
    session_maker = ReusedSessionMaker(session)

    await send_admin_review_reminders(bot, session_maker)

    assert len(bot.messages) == 1
    assert "Ko'rib chiqilmagan buyurtma" in bot.messages[0]["text"]
    assert booking.admin_review_reminder_sent_at is not None

    bot.messages.clear()
    await send_admin_review_reminders(bot, session_maker)

    assert bot.messages == []


@pytest.mark.asyncio
async def test_hold_expiring_reminder_notifies_client_and_admin_once(session, sample_venue, sample_event_type):
    await add_admin(session)
    booking = make_booking(
        sample_venue,
        sample_event_type,
        status=BookingStatus.HELD,
        hold_expires_at=now_utc() + datetime.timedelta(minutes=90),
    )
    session.add(booking)
    await session.commit()

    bot = FakeBot()
    session_maker = ReusedSessionMaker(session)

    await send_hold_expiring_reminders(bot, session_maker)

    assert {message["chat_id"] for message in bot.messages} == {555, 9001}
    assert booking.hold_expiring_reminder_sent_at is not None

    bot.messages.clear()
    await send_hold_expiring_reminders(bot, session_maker)

    assert bot.messages == []


@pytest.mark.asyncio
async def test_deposit_proof_review_reminder_sends_once(session, sample_venue, sample_event_type):
    await add_admin(session)
    booking = make_booking(
        sample_venue,
        sample_event_type,
        status=BookingStatus.DEPOSIT_SUBMITTED,
        deposit_submitted_at=now_utc() - datetime.timedelta(hours=3),
        deposit_paid_amount=750000,
    )
    session.add(booking)
    await session.commit()

    bot = FakeBot()
    session_maker = ReusedSessionMaker(session)

    await send_deposit_proof_review_reminders(bot, session_maker)

    assert len(bot.messages) == 1
    assert "Depozit tekshiruvi kutmoqda" in bot.messages[0]["text"]
    assert "750 000 so'm" in bot.messages[0]["text"]
    assert booking.deposit_proof_reminder_sent_at is not None

    bot.messages.clear()
    await send_deposit_proof_review_reminders(bot, session_maker)

    assert bot.messages == []


@pytest.mark.asyncio
async def test_event_reminders_send_week_and_tomorrow_once(session, sample_venue, sample_event_type):
    await add_admin(session)
    today = _today_tashkent()
    tomorrow_booking = make_booking(
        sample_venue,
        sample_event_type,
        status=BookingStatus.BOOKED,
        date=today + datetime.timedelta(days=1),
    )
    week_booking = make_booking(
        sample_venue,
        sample_event_type,
        status=BookingStatus.BOOKED,
        date=today + datetime.timedelta(days=4),
        client_telegram_id=556,
    )
    session.add_all([tomorrow_booking, week_booking])
    await session.commit()

    bot = FakeBot()
    session_maker = ReusedSessionMaker(session)

    await send_event_reminders(bot, session_maker)

    assert len(bot.messages) == 4
    assert tomorrow_booking.event_reminder_tomorrow_sent_at is not None
    assert tomorrow_booking.event_reminder_week_sent_at is None
    assert week_booking.event_reminder_week_sent_at is not None
    assert week_booking.event_reminder_tomorrow_sent_at is None

    bot.messages.clear()
    await send_event_reminders(bot, session_maker)

    assert bot.messages == []


# ---------------------------------------------------------------------------
# Waitlist notifications
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_waitlist_is_told_when_a_date_frees_up(
    session, sample_venue, sample_event_type
):
    from src.services.booking_service import BookingService
    from src.services.notifications import notify_waitlist_for_freed_dates
    from src.services.waitlist_service import WaitlistService

    day = datetime.date.today() + datetime.timedelta(days=60)
    booking = Booking(
        venue_id=sample_venue.id,
        event_type_id=sample_event_type.id,
        date=day,
        status=BookingStatus.BOOKED,
        client_name="Original",
        client_phone="+998900000000",
    )
    session.add(booking)
    await session.commit()

    waitlist = WaitlistService(session)
    await waitlist.join(sample_venue.id, day, 555001, client_name="Waiting One")
    await waitlist.join(sample_venue.id, day, 555002, client_name="Waiting Two")
    await session.commit()

    bot = FakeBot()
    maker = ReusedSessionMaker(session)

    # Nothing while the date is still taken.
    await notify_waitlist_for_freed_dates(bot, maker)
    assert bot.messages == []

    await BookingService(session).cancel(booking.id, reason="Bekor", actor_telegram_id=9)
    await session.commit()

    await notify_waitlist_for_freed_dates(bot, maker)

    assert {m["chat_id"] for m in bot.messages} == {555001, 555002}
    assert "bo'shadi" in bot.messages[0]["text"]
    # The venue name must survive into the message.
    assert sample_venue.name in bot.messages[0]["text"]


@pytest.mark.asyncio
async def test_waitlist_notification_fires_only_once(
    session, sample_venue, sample_event_type
):
    """Running the sweep repeatedly must not keep messaging the same client."""
    from src.services.notifications import notify_waitlist_for_freed_dates
    from src.services.waitlist_service import WaitlistService

    day = datetime.date.today() + datetime.timedelta(days=61)
    booking = Booking(
        venue_id=sample_venue.id,
        event_type_id=sample_event_type.id,
        date=day,
        status=BookingStatus.HELD,
        client_name="Original",
        client_phone="+998900000000",
        # Live at join time — you can only wait for a date that is actually taken.
        hold_expires_at=now_utc() + datetime.timedelta(hours=5),
    )
    session.add(booking)
    await session.commit()

    await WaitlistService(session).join(sample_venue.id, day, 555003)
    await session.commit()

    # The hold now lapses, freeing the date.
    booking.hold_expires_at = now_utc() - datetime.timedelta(hours=1)
    await session.commit()

    bot = FakeBot()
    maker = ReusedSessionMaker(session)

    await notify_waitlist_for_freed_dates(bot, maker)
    await notify_waitlist_for_freed_dates(bot, maker)
    await notify_waitlist_for_freed_dates(bot, maker)

    assert len(bot.messages) == 1
