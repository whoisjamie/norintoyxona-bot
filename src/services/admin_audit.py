from __future__ import annotations

import datetime
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import AdminActionAuditLog, Booking


BOOKING_AUDIT_FIELDS = (
    "id",
    "date",
    "status",
    "client_name",
    "client_phone",
    "guest_count",
    "venue_id",
    "event_type_id",
    "deposit_status",
    "deposit_method",
    "deposit_amount",
    "deposit_paid_amount",
    "hold_expires_at",
    "deposit_deadline_at",
    "confirmed_at",
    "declined_at",
    "cancelled_at",
    "cancellation_requested_at",
    "cancellation_requested_from_status",
    "rescheduled_from_date",
    "rescheduled_at",
    "admin_notes",
    "client_visible_notes",
    "decline_reason",
    "cancel_reason",
)


def snapshot_booking(booking: Booking | None) -> dict[str, Any] | None:
    if not booking:
        return None

    snapshot: dict[str, Any] = {}
    for field in BOOKING_AUDIT_FIELDS:
        value = getattr(booking, field, None)
        snapshot[field] = _jsonable(value)
    return snapshot


async def log_admin_action(
    session: AsyncSession,
    admin_telegram_id: int,
    action: str,
    booking_id: int | None = None,
    target_type: str | None = None,
    target_id: str | int | None = None,
    old_values: dict[str, Any] | None = None,
    new_values: dict[str, Any] | None = None,
    note: str | None = None,
) -> AdminActionAuditLog:
    audit_log = AdminActionAuditLog(
        admin_telegram_id=admin_telegram_id,
        action=action,
        booking_id=booking_id,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        old_values=_json_dumps(old_values),
        new_values=_json_dumps(new_values),
        note=note,
    )
    session.add(audit_log)
    await session.flush()
    return audit_log


async def snapshot_booking_by_id(
    session: AsyncSession,
    booking_id: int | None,
) -> dict[str, Any] | None:
    """Load a booking and snapshot it — the "before" half of an audit entry.

    Call this *before* mutating, then pass the result to `audit_booking_change`.
    """
    if not booking_id:
        return None
    booking = await session.get(Booking, int(booking_id))
    return snapshot_booking(booking)


async def audit_booking_change(
    session: AsyncSession,
    admin_telegram_id: int,
    action: str,
    old_snapshot: dict[str, Any] | None,
    booking: Booking,
    note: str | None = None,
) -> AdminActionAuditLog:
    """Record an admin-driven booking change with before/after snapshots.

    Shared by the bot handlers and the admin API so both produce identical
    audit rows.
    """
    return await log_admin_action(
        session=session,
        admin_telegram_id=admin_telegram_id,
        action=action,
        booking_id=booking.id,
        target_type="booking",
        target_id=booking.id,
        old_values=old_snapshot,
        new_values=snapshot_booking(booking),
        note=note,
    )


async def get_booking_audit_logs(
    session: AsyncSession,
    booking_id: int,
    limit: int = 20,
) -> list[AdminActionAuditLog]:
    result = await session.execute(
        select(AdminActionAuditLog)
        .where(AdminActionAuditLog.booking_id == booking_id)
        .order_by(AdminActionAuditLog.created_at.desc(), AdminActionAuditLog.id.desc())
        .limit(limit)
    )
    return list(result.scalars().all())


def _json_dumps(value: dict[str, Any] | None) -> str | None:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=True, sort_keys=True)


def _jsonable(value: Any) -> Any:
    if isinstance(value, datetime.datetime):
        return value.isoformat()
    if isinstance(value, datetime.date):
        return value.isoformat()
    if hasattr(value, "value"):
        return value.value
    return value
