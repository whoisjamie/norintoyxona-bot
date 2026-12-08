"""Admin dashboard API.

Every mutation follows the same shape as the bot's handlers:

    snapshot -> BookingService action -> audit -> commit -> notify

so a booking approved in the web panel is indistinguishable from one approved
via the inline buttons in Telegram, including its audit trail.
"""

from __future__ import annotations

import csv
import datetime
import io

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from src.api.deps import AdminDep, OwnerDep, SessionDep, SettingsDep
from src.api.schemas import VenueDetail, media_url
from src.api.schemas_admin import (
    AdminAuditEntry,
    AdminBookingDetail,
    AdminBookingPage,
    AdminBookingRow,
    AdminCalendar,
    AdminHistoryEntry,
    AdminMe,
    AdminNote,
    AdminSession,
    AdminStats,
    CalendarDay,
    LoginWidgetPayload,
    NotePayload,
    PriceRuleOut,
    PriceRulePayload,
    ReasonPayload,
    ReschedulePayload,
    VenueUpdatePayload,
    WaitlistWatcher,
)
from src.api.security.telegram_auth import TelegramAuthError, verify_login_widget
from src.api.security.tokens import issue_admin_token
from src.api.services import notify
from src.db.enums import ACTIVE_BOOKING_STATUSES, AdminRole, BookingStatus
from src.db.models import Admin, Booking, EventType, Venue, VenuePriceRule
from src.repositories.booking import BookingRepository
from src.services.admin_audit import (
    audit_booking_change,
    get_booking_audit_logs,
    log_admin_action,
    snapshot_booking_by_id,
)
from src.services.booking_service import BookingService, status_label_uz
from src.services.pricing_service import PricingService
from src.services.waitlist_service import WaitlistService

router = APIRouter(prefix="/admin")


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

@router.post("/auth/telegram", response_model=AdminSession)
async def login_with_telegram(
    payload: LoginWidgetPayload,
    session: SessionDep,
    settings: SettingsDep,
) -> AdminSession:
    """Exchange a signed Login Widget payload for an admin session token.

    Authorisation is the existing `admins` table — there are no separate
    accounts or passwords to manage.
    """
    try:
        identity = verify_login_widget(
            payload=payload.model_dump(exclude_none=True),
            bot_token=settings.bot_token,
            max_age_seconds=settings.init_data_max_age_seconds,
        )
    except TelegramAuthError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc

    admin = await session.scalar(
        select(Admin).where(Admin.user_id == identity.telegram_id)
    )
    if admin is None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Bu hisob administrator emas.",
        )

    token, ttl = issue_admin_token(
        telegram_id=admin.user_id,
        role=str(admin.role),
        secret=settings.jwt_secret,
        ttl_seconds=settings.jwt_ttl_seconds,
        algorithm=settings.jwt_algorithm,
    )
    return AdminSession(
        access_token=token,
        expires_in=ttl,
        telegram_id=admin.user_id,
        role=str(admin.role),
    )


@router.get("/me", response_model=AdminMe)
async def get_admin_me(admin: AdminDep) -> AdminMe:
    return AdminMe(
        telegram_id=admin.user_id,
        role=str(admin.role),
        is_owner=str(admin.role) == AdminRole.OWNER,
    )


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------

def _parse_statuses(raw: list[str] | None) -> list[BookingStatus] | None:
    if not raw:
        return None
    try:
        return [BookingStatus(value) for value in raw]
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Unknown status: {exc}") from exc


@router.get("/bookings", response_model=AdminBookingPage)
async def list_bookings(
    session: SessionDep,
    _: AdminDep,
    status_filter: list[str] | None = Query(default=None, alias="status"),
    venue_id: int | None = None,
    date_from: datetime.date | None = Query(default=None, alias="from"),
    date_to: datetime.date | None = Query(default=None, alias="to"),
    q: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> AdminBookingPage:
    repo = BookingRepository(session)
    rows, total = await repo.search_admin_bookings(
        statuses=_parse_statuses(status_filter),
        venue_id=venue_id,
        date_from=date_from,
        date_to=date_to,
        query=q,
        offset=(page - 1) * page_size,
        limit=page_size,
    )
    return AdminBookingPage(
        items=[AdminBookingRow.from_booking(b) for b in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


async def _load_booking_detail(session, booking_id: int) -> Booking:
    booking = await session.scalar(
        select(Booking)
        .where(Booking.id == booking_id)
        .options(
            selectinload(Booking.venue),
            selectinload(Booking.event_type),
            selectinload(Booking.status_history),
            selectinload(Booking.booking_notes),
        )
        # Sessions run with expire_on_commit=False, so a booking already in the
        # identity map keeps its previously loaded collections. Without this,
        # the response after adding a note or acting on a booking would omit
        # the very change that was just made.
        .execution_options(populate_existing=True)
    )
    if not booking:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Buyurtma topilmadi.")
    return booking


@router.get("/bookings/{booking_id}", response_model=AdminBookingDetail)
async def get_booking(booking_id: int, session: SessionDep, _: AdminDep) -> AdminBookingDetail:
    booking = await _load_booking_detail(session, booking_id)
    audit_logs = await get_booking_audit_logs(session, booking_id, limit=50)

    base = AdminBookingRow.from_booking(booking)
    return AdminBookingDetail(
        **base.model_dump(),
        deposit_amount=booking.deposit_amount,
        deposit_paid_amount=booking.deposit_paid_amount,
        deposit_method=str(booking.deposit_method) if booking.deposit_method else None,
        deposit_proof_url=(
            media_url(booking.deposit_proof_file_id) if booking.deposit_proof_file_id else None
        ),
        deposit_rejection_reason=booking.deposit_rejection_reason,
        decline_reason=booking.decline_reason,
        cancel_reason=booking.cancel_reason,
        cancellation_request_reason=booking.cancellation_request_reason,
        reschedule_reason=booking.reschedule_reason,
        rescheduled_from_date=booking.rescheduled_from_date,
        quoted_price_per_guest=booking.quoted_price_per_guest,
        quoted_total=booking.quoted_total,
        venue=VenueDetail.from_venue(booking.venue) if booking.venue else None,
        # Admins see everything, including internal notes.
        notes=[
            AdminNote.model_validate(n)
            for n in booking.booking_notes
            if n.deleted_at is None
        ],
        history=[AdminHistoryEntry.model_validate(h) for h in booking.status_history],
        audit_log=[AdminAuditEntry.model_validate(a) for a in audit_logs],
        # Who else wants this date — the follow-up list if this booking falls
        # through, and a reason to chase the client harder if it does not.
        waitlist=[
            WaitlistWatcher.model_validate(w)
            for w in await WaitlistService(session).list_for_date(
                booking.venue_id, booking.date
            )
        ],
    )


@router.get("/calendar", response_model=AdminCalendar)
async def get_calendar(
    session: SessionDep,
    _: AdminDep,
    year: int = Query(ge=2000, le=2200),
    month: int = Query(ge=1, le=12),
    venue_id: int | None = None,
) -> AdminCalendar:
    start = datetime.date(year, month, 1)
    end = datetime.date(year + (month == 12), (month % 12) + 1, 1) - datetime.timedelta(days=1)

    conditions = [Booking.date >= start, Booking.date <= end]
    if venue_id is not None:
        conditions.append(Booking.venue_id == venue_id)

    rows = list(
        await session.scalars(
            select(Booking)
            .where(*conditions)
            .options(selectinload(Booking.event_type))
            .order_by(Booking.date)
        )
    )

    # One query for the whole month rather than one per day.
    waitlist_service = WaitlistService(session)
    waiting: dict[tuple[int, datetime.date], int] = {}
    for booking_venue_id in {b.venue_id for b in rows}:
        counts = await waitlist_service.count_for_dates(
            booking_venue_id, [b.date for b in rows if b.venue_id == booking_venue_id]
        )
        for day, count in counts.items():
            waiting[(booking_venue_id, day)] = count

    return AdminCalendar(
        venue_id=venue_id,
        year=year,
        month=month,
        days=[
            CalendarDay(
                date=b.date,
                booking_id=b.id,
                waiting_count=waiting.get((b.venue_id, b.date), 0),
                status=str(b.status),
                status_label=status_label_uz(b.status),
                client_name=b.client_name,
                event_type_name=b.event_type.name if b.event_type else None,
            )
            for b in rows
        ],
    )


@router.get("/stats", response_model=AdminStats)
async def get_stats(session: SessionDep, _: AdminDep) -> AdminStats:
    status_rows = await session.execute(
        select(Booking.status, func.count()).group_by(Booking.status)
    )
    by_status = {str(s): int(c) for s, c in status_rows}

    today = datetime.date.today()
    upcoming = await session.scalar(
        select(func.count())
        .select_from(Booking)
        .where(
            Booking.date >= today,
            Booking.date <= today + datetime.timedelta(days=30),
            Booking.status.in_(ACTIVE_BOOKING_STATUSES),
        )
    )
    needs_action = await session.scalar(
        select(func.count())
        .select_from(Booking)
        .where(
            Booking.status.in_(
                [
                    BookingStatus.HELD,
                    BookingStatus.DEPOSIT_SUBMITTED,
                    BookingStatus.CANCELLATION_REQUESTED,
                ]
            )
        )
    )

    top_venue = await session.scalar(
        select(Venue.name)
        .join(Booking, Booking.venue_id == Venue.id)
        .group_by(Venue.name)
        .order_by(func.count().desc())
        .limit(1)
    )
    top_event = await session.scalar(
        select(EventType.name)
        .join(Booking, Booking.event_type_id == EventType.id)
        .group_by(EventType.name)
        .order_by(func.count().desc())
        .limit(1)
    )

    return AdminStats(
        by_status=by_status,
        upcoming_30_days=int(upcoming or 0),
        needs_action=int(needs_action or 0),
        top_venue=top_venue,
        top_event_type=top_event,
    )


@router.get("/venues", response_model=list[VenueDetail])
async def list_venues(session: SessionDep, _: AdminDep) -> list[VenueDetail]:
    rows = await session.scalars(select(Venue).order_by(Venue.name))
    return [VenueDetail.from_venue(v) for v in rows]


@router.get("/export.csv")
async def export_csv(session: SessionDep, _: OwnerDep) -> Response:
    """Confirmed future bookings as CSV. Owner only, mirroring the bot."""
    rows = await session.scalars(
        select(Booking)
        .where(Booking.date >= datetime.date.today(), Booking.status == BookingStatus.BOOKED)
        .options(selectinload(Booking.venue), selectinload(Booking.event_type))
        .order_by(Booking.date)
    )

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["ID", "Sana", "To'yxona", "Tadbir", "Mijoz", "Telefon", "Mehmonlar", "Depozit"])
    for b in rows:
        writer.writerow(
            [
                b.id,
                b.date.isoformat(),
                b.venue.name if b.venue else "",
                b.event_type.name if b.event_type else "",
                b.client_name or "",
                b.client_phone or "",
                b.guest_count or "",
                b.deposit_paid_amount or b.deposit_amount or "",
            ]
        )

    return Response(
        # BOM so Excel opens Uzbek text correctly.
        content="﻿" + buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": (
                f'attachment; filename="bookings_{datetime.date.today().isoformat()}.csv"'
            )
        },
    )


# ---------------------------------------------------------------------------
# Mutations
# ---------------------------------------------------------------------------

async def _apply(
    session,
    admin: Admin,
    booking_id: int,
    action_name: str,
    run,
    note: str | None = None,
) -> Booking:
    """snapshot -> act -> audit -> commit, identical to the bot handlers."""
    old_snapshot = await snapshot_booking_by_id(session, booking_id)
    booking = await run(BookingService(session))
    await audit_booking_change(
        session, admin.user_id, action_name, old_snapshot, booking, note=note
    )
    await session.commit()
    return await _load_booking_detail(session, booking_id)


async def _notify_client(background: BackgroundTasks, booking_id: int, with_pdf: bool = False) -> None:
    background.add_task(notify.announce_status_change, booking_id, with_pdf)


@router.post("/bookings/{booking_id}/confirm", response_model=AdminBookingRow)
async def confirm_booking(
    booking_id: int, session: SessionDep, admin: AdminDep, background: BackgroundTasks
) -> AdminBookingRow:
    """Initial approval: asks the client for a deposit."""
    booking = await _apply(
        session, admin, booking_id, "deposit_requested",
        lambda s: s.request_deposit(booking_id, actor_telegram_id=admin.user_id),
    )
    await _notify_client(background, booking_id)
    return AdminBookingRow.from_booking(booking)


@router.post("/bookings/{booking_id}/decline", response_model=AdminBookingRow)
async def decline_booking(
    booking_id: int,
    payload: ReasonPayload,
    session: SessionDep,
    admin: AdminDep,
    background: BackgroundTasks,
) -> AdminBookingRow:
    booking = await _apply(
        session, admin, booking_id, "booking_declined",
        lambda s: s.decline(booking_id, reason=payload.reason, actor_telegram_id=admin.user_id),
    )
    await _notify_client(background, booking_id)
    return AdminBookingRow.from_booking(booking)


@router.post("/bookings/{booking_id}/deposit/approve", response_model=AdminBookingRow)
async def approve_deposit(
    booking_id: int, session: SessionDep, admin: AdminDep, background: BackgroundTasks
) -> AdminBookingRow:
    booking = await _apply(
        session, admin, booking_id, "deposit_approved_booking_confirmed",
        lambda s: s.approve_deposit_and_confirm(booking_id, actor_telegram_id=admin.user_id),
    )
    # Confirmation also sends the PDF receipt, same as the bot.
    await _notify_client(background, booking_id, with_pdf=True)
    return AdminBookingRow.from_booking(booking)


@router.post("/bookings/{booking_id}/deposit/reject", response_model=AdminBookingRow)
async def reject_deposit(
    booking_id: int,
    payload: ReasonPayload,
    session: SessionDep,
    admin: AdminDep,
    background: BackgroundTasks,
) -> AdminBookingRow:
    booking = await _apply(
        session, admin, booking_id, "deposit_rejected",
        lambda s: s.reject_deposit(
            booking_id, reason=payload.reason, actor_telegram_id=admin.user_id
        ),
    )
    background.add_task(notify.announce_deposit_rejected, booking_id)
    return AdminBookingRow.from_booking(booking)


@router.post("/bookings/{booking_id}/deposit/in-person", response_model=AdminBookingRow)
async def mark_in_person_deposit(
    booking_id: int, session: SessionDep, admin: AdminDep, background: BackgroundTasks
) -> AdminBookingRow:
    booking = await _apply(
        session, admin, booking_id, "in_person_deposit_confirmed",
        lambda s: s.mark_in_person_deposit(booking_id, actor_telegram_id=admin.user_id),
    )
    await _notify_client(background, booking_id, with_pdf=True)
    return AdminBookingRow.from_booking(booking)


@router.post("/bookings/{booking_id}/cancel", response_model=AdminBookingRow)
async def cancel_booking(
    booking_id: int,
    payload: ReasonPayload,
    session: SessionDep,
    admin: AdminDep,
    background: BackgroundTasks,
) -> AdminBookingRow:
    if not (payload.reason or "").strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Bekor qilish sababi majburiy.")
    booking = await _apply(
        session, admin, booking_id, "booking_cancelled",
        lambda s: s.cancel(booking_id, reason=payload.reason, actor_telegram_id=admin.user_id),
    )
    await _notify_client(background, booking_id)
    return AdminBookingRow.from_booking(booking)


@router.post("/bookings/{booking_id}/reschedule", response_model=AdminBookingRow)
async def reschedule_booking(
    booking_id: int,
    payload: ReschedulePayload,
    session: SessionDep,
    admin: AdminDep,
    background: BackgroundTasks,
) -> AdminBookingRow:
    """Conflicts on the new date surface as 409 via the app exception handlers."""
    booking = await _apply(
        session, admin, booking_id, "booking_rescheduled",
        lambda s: s.reschedule(
            booking_id,
            new_date=payload.date,
            reason=payload.reason,
            actor_telegram_id=admin.user_id,
        ),
    )
    background.add_task(notify.announce_rescheduled, booking_id)
    return AdminBookingRow.from_booking(booking)


@router.post("/bookings/{booking_id}/cancellation/approve", response_model=AdminBookingRow)
async def approve_cancellation(
    booking_id: int,
    payload: ReasonPayload,
    session: SessionDep,
    admin: AdminDep,
    background: BackgroundTasks,
) -> AdminBookingRow:
    booking = await _apply(
        session, admin, booking_id, "cancellation_approved",
        lambda s: s.cancel(
            booking_id,
            reason=payload.reason or "Mijoz so'roviga ko'ra bekor qilindi.",
            actor_telegram_id=admin.user_id,
        ),
    )
    await _notify_client(background, booking_id)
    return AdminBookingRow.from_booking(booking)


@router.post("/bookings/{booking_id}/cancellation/reject", response_model=AdminBookingRow)
async def reject_cancellation(
    booking_id: int,
    payload: ReasonPayload,
    session: SessionDep,
    admin: AdminDep,
    background: BackgroundTasks,
) -> AdminBookingRow:
    booking = await _apply(
        session, admin, booking_id, "cancellation_rejected",
        lambda s: s.reject_cancellation(
            booking_id, reason=payload.reason, actor_telegram_id=admin.user_id
        ),
    )
    background.add_task(notify.announce_cancellation_rejected, booking_id)
    return AdminBookingRow.from_booking(booking)


@router.post("/bookings/{booking_id}/notes", response_model=AdminBookingDetail)
async def add_admin_note(
    booking_id: int, payload: NotePayload, session: SessionDep, admin: AdminDep
) -> AdminBookingDetail:
    """Internal note — never shown to the client."""
    service = BookingService(session)
    await service.add_admin_note(booking_id, payload.text, actor_telegram_id=admin.user_id)
    await session.commit()
    return await get_booking(booking_id, session, admin)


@router.post("/bookings/{booking_id}/client-message", response_model=AdminBookingDetail)
async def add_client_message(
    booking_id: int,
    payload: NotePayload,
    session: SessionDep,
    admin: AdminDep,
    background: BackgroundTasks,
) -> AdminBookingDetail:
    """A message the client sees, delivered to their Telegram chat too."""
    service = BookingService(session)
    await service.add_client_visible_message(
        booking_id, payload.text, actor_telegram_id=admin.user_id
    )
    await session.commit()
    background.add_task(notify.announce_client_message, booking_id, payload.text)
    return await get_booking(booking_id, session, admin)


@router.patch("/venues/{venue_id}", response_model=VenueDetail)
async def update_venue(
    venue_id: int,
    payload: VenueUpdatePayload,
    session: SessionDep,
    owner: OwnerDep,
) -> VenueDetail:
    """Owner-only venue settings. Photos stay in the bot, where file_ids come from."""
    venue = await session.get(Venue, venue_id)
    if not venue:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "To'yxona topilmadi.")

    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(venue, field, value)

    from src.services.admin_audit import log_admin_action

    await log_admin_action(
        session=session,
        admin_telegram_id=owner.user_id,
        action="venue_updated",
        target_type="venue",
        target_id=venue_id,
        new_values={k: str(v) for k, v in changes.items()},
    )
    await session.commit()
    await session.refresh(venue)
    return VenueDetail.from_venue(venue)


# ---------------------------------------------------------------------------
# Price rules (owner only)
# ---------------------------------------------------------------------------

@router.get("/venues/{venue_id}/price-rules", response_model=list[PriceRuleOut])
async def list_price_rules(
    venue_id: int, session: SessionDep, _: AdminDep
) -> list[PriceRuleOut]:
    rules = await PricingService(session).list_rules(venue_id)
    return [PriceRuleOut.model_validate(r) for r in rules]


@router.post(
    "/venues/{venue_id}/price-rules",
    response_model=PriceRuleOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_price_rule(
    venue_id: int,
    payload: PriceRulePayload,
    session: SessionDep,
    owner: OwnerDep,
) -> PriceRuleOut:
    if not await session.get(Venue, venue_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "To'yxona topilmadi.")
    if payload.date_from and payload.date_to and payload.date_to < payload.date_from:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Sana oralig'i noto'g'ri.")

    rule = VenuePriceRule(venue_id=venue_id, **payload.model_dump())
    session.add(rule)
    await log_admin_action(
        session=session,
        admin_telegram_id=owner.user_id,
        action="price_rule_created",
        target_type="venue",
        target_id=venue_id,
        new_values={k: str(v) for k, v in payload.model_dump().items()},
    )
    await session.commit()
    await session.refresh(rule)
    return PriceRuleOut.model_validate(rule)


@router.delete(
    "/venues/{venue_id}/price-rules/{rule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def delete_price_rule(
    venue_id: int, rule_id: int, session: SessionDep, owner: OwnerDep
) -> Response:
    rule = await session.get(VenuePriceRule, rule_id)
    if not rule or rule.venue_id != venue_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Qoida topilmadi.")

    await log_admin_action(
        session=session,
        admin_telegram_id=owner.user_id,
        action="price_rule_deleted",
        target_type="venue",
        target_id=venue_id,
        old_values={"name": rule.name, "price_per_guest": str(rule.price_per_guest)},
    )
    await session.delete(rule)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
