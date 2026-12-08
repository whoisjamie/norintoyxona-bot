from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response, status

from src.api.deps import SessionDep, UserDep
from src.api.schemas import WaitlistEntryOut, WaitlistJoinIn
from src.db.models import Venue
from src.services.waitlist_service import DateIsFreeError, WaitlistService

router = APIRouter()


@router.get("/waitlist", response_model=list[WaitlistEntryOut])
async def list_my_waitlist(session: SessionDep, user: UserDep) -> list[WaitlistEntryOut]:
    entries = await WaitlistService(session).list_for_client(user.telegram_id)
    return [WaitlistEntryOut.from_entry(e) for e in entries]


@router.post("/waitlist", response_model=WaitlistEntryOut, status_code=status.HTTP_201_CREATED)
async def join_waitlist(
    payload: WaitlistJoinIn,
    session: SessionDep,
    user: UserDep,
) -> WaitlistEntryOut:
    """Join the queue for a taken date.

    Idempotent — joining twice returns the existing entry rather than 409, so
    a double tap is harmless.
    """
    if not await session.get(Venue, payload.venue_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "To'yxona topilmadi.")

    service = WaitlistService(session)
    try:
        entry = await service.join(
            venue_id=payload.venue_id,
            date=payload.date,
            # Identity from verified initData, never from the body.
            client_telegram_id=user.telegram_id,
            client_name=(payload.client_name or user.full_name),
            client_phone=(payload.client_phone or user.phone_number),
            guest_count=payload.guest_count,
        )
    except DateIsFreeError as exc:
        # Not an error the client caused — tell them to just book it.
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc

    await session.commit()
    # A freshly inserted entry has no loaded `venue`, and touching it during
    # serialisation would attempt lazy IO outside the async context. Load it
    # explicitly rather than relying on the venue happening to be cached.
    await session.refresh(entry, ["venue"])
    return WaitlistEntryOut.from_entry(entry)


@router.delete(
    "/waitlist/{entry_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    # Explicit: a `-> None` annotation alone makes FastAPI infer a JSON body,
    # which 204 forbids.
    response_class=Response,
)
async def leave_waitlist(entry_id: int, session: SessionDep, user: UserDep) -> Response:
    service = WaitlistService(session)
    # Ownership is enforced inside the service against the verified id.
    await service.leave(entry_id, user.telegram_id)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
