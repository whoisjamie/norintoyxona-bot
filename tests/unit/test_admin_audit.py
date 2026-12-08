import datetime
import json

import pytest

from src.services.admin_audit import get_booking_audit_logs, log_admin_action, snapshot_booking
from src.services.booking_service import BookingRequest, BookingService


@pytest.mark.asyncio
async def test_admin_audit_log_stores_before_after_snapshots(session, sample_venue, sample_event_type):
    service = BookingService(session)
    booking = await service.create_soft_hold(
        BookingRequest(
            venue_id=sample_venue.id,
            event_type_id=sample_event_type.id,
            date=datetime.date.today() + datetime.timedelta(days=45),
            client_name="Audit Client",
            client_phone="+998901234567",
            guest_count=120,
            client_telegram_id=123,
        )
    )
    old_snapshot = snapshot_booking(booking)

    booking.client_name = "Updated Audit Client"
    new_snapshot = snapshot_booking(booking)
    await log_admin_action(
        session=session,
        admin_telegram_id=999,
        action="test_update",
        booking_id=booking.id,
        target_type="booking",
        target_id=booking.id,
        old_values=old_snapshot,
        new_values=new_snapshot,
        note="Changed client name",
    )
    await session.commit()

    logs = await get_booking_audit_logs(session, booking.id)

    assert len(logs) == 1
    assert logs[0].admin_telegram_id == 999
    assert logs[0].action == "test_update"
    assert json.loads(logs[0].old_values)["client_name"] == "Audit Client"
    assert json.loads(logs[0].new_values)["client_name"] == "Updated Audit Client"
    assert logs[0].note == "Changed client name"
