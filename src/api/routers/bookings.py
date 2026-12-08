from __future__ import annotations

import datetime

from aiogram.types import BufferedInputFile
from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, UploadFile, status

from src.api.deps import SessionDep, UserDep
from src.api.schemas import (
    BookingCreate,
    BookingDetail,
    BookingSummary,
    CancellationRequestIn,
    NoteOut,
    TimelineEntry,
    VenueDetail,
)
from src.api.services import notify
from src.db.enums import ACTIVE_BOOKING_STATUSES, BookingStatus, DepositMethod
from src.db.models import EventType, Venue
from src.repositories.booking import BookingRepository
from src.services.booking_service import BookingRequest, BookingService

router = APIRouter()

MAX_PROOF_BYTES = 10 * 1024 * 1024
ALLOWED_PROOF_TYPES = {"image/jpeg", "image/png", "image/webp"}

# Mirrors the guards inside BookingService, so the UI can hide actions that
# the service would reject anyway.
DEPOSIT_SUBMITTABLE = {BookingStatus.HELD, BookingStatus.DEPOSIT_PENDING}


def _can_submit_deposit(status_value) -> bool:
    return BookingStatus(status_value) in DEPOSIT_SUBMITTABLE


def _can_request_cancellation(status_value) -> bool:
    current = BookingStatus(status_value)
    return current in ACTIVE_BOOKING_STATUSES and current != BookingStatus.CANCELLATION_REQUESTED


@router.get("/bookings", response_model=list[BookingSummary])
async def list_my_bookings(session: SessionDep, user: UserDep) -> list[BookingSummary]:
    repo = BookingRepository(session)
    bookings = await repo.get_user_bookings(user.telegram_id)
    return [BookingSummary.from_booking(b) for b in bookings]


@router.get("/bookings/{booking_id}", response_model=BookingDetail)
async def get_my_booking(booking_id: int, session: SessionDep, user: UserDep) -> BookingDetail:
    repo = BookingRepository(session)
    booking = await repo.get_user_booking_detail(user.telegram_id, booking_id)
    if not booking:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Buyurtma topilmadi.")

    summary = BookingSummary.from_booking(booking)
    return BookingDetail(
        **summary.model_dump(),
        client_name=booking.client_name,
        client_phone=booking.client_phone,
        hold_expires_at=booking.hold_expires_at,
        deposit_deadline_at=booking.deposit_deadline_at,
        deposit_amount=booking.deposit_amount,
        deposit_paid_amount=booking.deposit_paid_amount,
        deposit_method=str(booking.deposit_method) if booking.deposit_method else None,
        deposit_rejection_reason=booking.deposit_rejection_reason,
        decline_reason=booking.decline_reason,
        cancel_reason=booking.cancel_reason,
        rescheduled_from_date=booking.rescheduled_from_date,
        quoted_price_per_guest=booking.quoted_price_per_guest,
        quoted_total=booking.quoted_total,
        can_submit_deposit=_can_submit_deposit(booking.status),
        can_request_cancellation=_can_request_cancellation(booking.status),
        venue=VenueDetail.from_venue(booking.venue) if booking.venue else None,
        # Only notes and history the admin marked client-visible.
        messages=[
            NoteOut.model_validate(n)
            for n in booking.booking_notes
            if n.visible_to_client and n.deleted_at is None
        ],
        timeline=[
            TimelineEntry.model_validate(h)
            for h in booking.status_history
            if h.visible_to_client
        ],
    )


@router.post("/bookings", response_model=BookingSummary, status_code=status.HTTP_201_CREATED)
async def create_booking(
    payload: BookingCreate,
    session: SessionDep,
    user: UserDep,
    background: BackgroundTasks,
) -> BookingSummary:
    """Create a soft hold.

    Conflicts surface as 409 from two places: the service's own check, and the
    partial unique index if another request wins the race in between. Both are
    handled by the app-level exception handlers.
    """
    if not await session.get(Venue, payload.venue_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "To'yxona topilmadi.")
    if not await session.get(EventType, payload.event_type_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tadbir turi topilmadi.")

    service = BookingService(session)
    booking = await service.create_soft_hold(
        BookingRequest(
            venue_id=payload.venue_id,
            event_type_id=payload.event_type_id,
            date=payload.date,
            client_name=payload.client_name.strip(),
            client_phone=payload.client_phone.strip(),
            guest_count=payload.guest_count,
            # Identity comes from verified initData, never from the request body.
            client_telegram_id=user.telegram_id,
        )
    )

    # Keep the profile in step with what the client just typed, matching the
    # chat flow's behaviour.
    user.full_name = payload.client_name.strip()
    user.phone_number = payload.client_phone.strip()

    await session.commit()

    booking = await BookingRepository(session).get_user_booking_detail(
        user.telegram_id, booking.id
    )
    background.add_task(notify.announce_new_booking, booking.id)
    return BookingSummary.from_booking(booking)


@router.post("/bookings/{booking_id}/deposit/proof", response_model=BookingSummary)
async def submit_deposit_proof(
    booking_id: int,
    session: SessionDep,
    user: UserDep,
    background: BackgroundTasks,
    paid_amount: int = Form(...),
    file: UploadFile = File(...),
) -> BookingSummary:
    """Upload a payment screenshot.

    A Mini App cannot mint a Telegram file_id, so the image is sent to the
    admin chat first and the resulting file_id is what gets stored — keeping
    `deposit_proof_file_id` meaningful for the bot's existing admin screens.
    """
    repo = BookingRepository(session)
    booking = await repo.get_user_booking_detail(user.telegram_id, booking_id)
    if not booking:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Buyurtma topilmadi.")

    if file.content_type not in ALLOWED_PROOF_TYPES:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            "Faqat JPEG, PNG yoki WEBP rasm yuborish mumkin.",
        )

    content = await file.read()
    if not content:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Fayl bo'sh.")
    if len(content) > MAX_PROOF_BYTES:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            "Rasm hajmi 10 MB dan oshmasligi kerak.",
        )

    bot = notify.get_bot()
    sent = await bot.send_photo(
        chat_id=user.telegram_id,
        photo=BufferedInputFile(content, filename=file.filename or "deposit.jpg"),
        caption="💳 Depozit skrinshoti (ilova orqali yuborildi).",
    )
    file_id = sent.photo[-1].file_id

    service = BookingService(session)
    await service.submit_deposit_proof(
        booking_id=booking_id,
        file_id=file_id,
        method=DepositMethod.TRANSFER,
        paid_amount=paid_amount,
    )
    await session.commit()

    background.add_task(notify.announce_deposit_submitted, booking_id)
    refreshed = await repo.get_user_booking_detail(user.telegram_id, booking_id)
    return BookingSummary.from_booking(refreshed)


@router.post("/bookings/{booking_id}/deposit/in-person", response_model=BookingSummary)
async def declare_in_person_deposit(
    booking_id: int,
    session: SessionDep,
    user: UserDep,
    background: BackgroundTasks,
) -> BookingSummary:
    repo = BookingRepository(session)
    if not await repo.get_user_booking_detail(user.telegram_id, booking_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Buyurtma topilmadi.")

    service = BookingService(session)
    await service.declare_in_person_deposit(booking_id)
    await session.commit()

    background.add_task(notify.announce_deposit_submitted, booking_id)
    refreshed = await repo.get_user_booking_detail(user.telegram_id, booking_id)
    return BookingSummary.from_booking(refreshed)


@router.post("/bookings/{booking_id}/cancellation-request", response_model=BookingSummary)
async def request_cancellation(
    booking_id: int,
    payload: CancellationRequestIn,
    session: SessionDep,
    user: UserDep,
    background: BackgroundTasks,
) -> BookingSummary:
    repo = BookingRepository(session)
    if not await repo.get_user_booking_detail(user.telegram_id, booking_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Buyurtma topilmadi.")

    service = BookingService(session)
    # Ownership is re-checked inside the service against the verified id.
    await service.request_cancellation(
        booking_id=booking_id,
        client_telegram_id=user.telegram_id,
        reason=payload.reason,
    )
    await session.commit()

    background.add_task(notify.announce_cancellation_requested, booking_id)
    refreshed = await repo.get_user_booking_detail(user.telegram_id, booking_id)
    return BookingSummary.from_booking(refreshed)
