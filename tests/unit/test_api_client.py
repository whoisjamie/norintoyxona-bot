"""End-to-end tests for the client-facing API, over ASGI (no network).

The DB session and settings are overridden; everything else — auth, routers,
exception handlers, BookingService — runs for real.
"""

import datetime

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from src.api.config import ApiSettings, get_settings
from src.api.deps import get_session
from src.api.main import create_app
from src.db.enums import BookingStatus
from src.db.models import Booking
from tests.unit.test_telegram_auth import BOT_TOKEN, TEST_SECRET, build_init_data

CLIENT_TELEGRAM_ID = 555001


@pytest.fixture
def api_settings() -> ApiSettings:
    return ApiSettings(
        bot_token=BOT_TOKEN,
        jwt_secret=TEST_SECRET,
        cors_origins="https://app.example.com",
        debug=True,
    )


@pytest_asyncio.fixture
async def client(session, api_settings) -> AsyncClient:
    app = create_app(api_settings)
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_settings] = lambda: api_settings

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


def auth(init_data: str | None = None) -> dict:
    return {"Authorization": f"tma {init_data or build_init_data(CLIENT_TELEGRAM_ID)}"}


def future(days: int) -> str:
    return (datetime.date.today() + datetime.timedelta(days=days)).isoformat()


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------

async def test_health_needs_no_auth(client):
    assert (await client.get("/health")).status_code == 200


@pytest.mark.parametrize(
    "path",
    ["/api/v1/me", "/api/v1/venues", "/api/v1/bookings", "/api/v1/event-types"],
)
async def test_endpoints_reject_missing_auth(client, path):
    assert (await client.get(path)).status_code == 401


async def test_endpoints_reject_forged_init_data(client):
    forged = build_init_data(CLIENT_TELEGRAM_ID).replace("hash=", "hash=deadbeef")[:-1]

    response = await client.get("/api/v1/venues", headers=auth(forged))

    assert response.status_code == 401


async def test_wrong_auth_scheme_is_rejected(client):
    response = await client.get(
        "/api/v1/venues", headers={"Authorization": f"Bearer {build_init_data()}"}
    )

    assert response.status_code == 401


# ---------------------------------------------------------------------------
# Reference data
# ---------------------------------------------------------------------------

async def test_me_upserts_the_caller(client, session):
    response = await client.get("/api/v1/me", headers=auth())

    assert response.status_code == 200
    assert response.json()["telegram_id"] == CLIENT_TELEGRAM_ID
    assert response.json()["full_name"] == "Dilnoza Rasulova"


async def test_list_venues_exposes_photo_urls(client, sample_venue, session):
    sample_venue.photo_file_ids = "AgACAgIAAx0-photo-one,AgACAgIAAx0-photo-two"
    await session.commit()

    response = await client.get("/api/v1/venues", headers=auth())

    assert response.status_code == 200
    body = response.json()
    assert body[0]["name"] == sample_venue.name
    assert body[0]["photos"] == [
        "/api/v1/media/AgACAgIAAx0-photo-one",
        "/api/v1/media/AgACAgIAAx0-photo-two",
    ]


async def test_venue_detail_includes_deposit_terms(client, sample_venue):
    response = await client.get(f"/api/v1/venues/{sample_venue.id}", headers=auth())

    assert response.status_code == 200
    assert response.json()["deposit_card_number"] == "8600000000000000"
    assert response.json()["deposit_deadline_hours"] == 24


async def test_missing_venue_is_404(client):
    assert (await client.get("/api/v1/venues/98765", headers=auth())).status_code == 404


# ---------------------------------------------------------------------------
# Availability
# ---------------------------------------------------------------------------

async def test_availability_marks_past_and_booked_days(
    client, session, sample_venue, sample_event_type
):
    booked_day = datetime.date.today() + datetime.timedelta(days=10)
    session.add(
        Booking(
            venue_id=sample_venue.id,
            event_type_id=sample_event_type.id,
            date=booked_day,
            status=BookingStatus.BOOKED,
            client_name="Someone",
            client_phone="+998900000000",
        )
    )
    await session.commit()

    start = datetime.date.today() - datetime.timedelta(days=2)
    end = datetime.date.today() + datetime.timedelta(days=20)
    response = await client.get(
        f"/api/v1/venues/{sample_venue.id}/availability",
        params={"from": start.isoformat(), "to": end.isoformat()},
        headers=auth(),
    )

    days = response.json()["days"]
    assert response.status_code == 200
    assert days[booked_day.isoformat()] == {"status": "booked"}
    # today is never bookable — create_soft_hold requires a strictly future date
    assert days[datetime.date.today().isoformat()] == {"status": "past"}
    # a free future day is simply absent
    assert (datetime.date.today() + datetime.timedelta(days=11)).isoformat() not in days


async def test_availability_rejects_inverted_range(client, sample_venue):
    response = await client.get(
        f"/api/v1/venues/{sample_venue.id}/availability",
        params={"from": future(30), "to": future(5)},
        headers=auth(),
    )

    assert response.status_code == 422


# ---------------------------------------------------------------------------
# Booking creation
# ---------------------------------------------------------------------------

def booking_payload(venue_id, event_type_id, days_ahead=30) -> dict:
    return {
        "venue_id": venue_id,
        "event_type_id": event_type_id,
        "date": future(days_ahead),
        "client_name": "Dilnoza Rasulova",
        "client_phone": "+998901234567",
        "guest_count": 250,
    }


async def test_create_booking_makes_a_soft_hold(
    client, session, sample_venue, sample_event_type
):
    response = await client.post(
        "/api/v1/bookings",
        json=booking_payload(sample_venue.id, sample_event_type.id),
        headers=auth(),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == BookingStatus.HELD
    assert body["status_label"] == "Vaqtincha band"
    assert body["venue_name"] == sample_venue.name

    stored = await session.get(Booking, body["id"])
    # identity must come from initData, not from anything the client sent
    assert stored.client_telegram_id == CLIENT_TELEGRAM_ID
    assert stored.hold_expires_at is not None


async def test_double_booking_the_same_date_conflicts(
    client, sample_venue, sample_event_type
):
    payload = booking_payload(sample_venue.id, sample_event_type.id)

    first = await client.post("/api/v1/bookings", json=payload, headers=auth())
    second = await client.post(
        "/api/v1/bookings",
        json=payload,
        headers=auth(build_init_data(telegram_id=999888)),
    )

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["code"] == "date_taken"


async def test_past_dates_are_rejected(client, sample_venue, sample_event_type):
    payload = booking_payload(sample_venue.id, sample_event_type.id)
    payload["date"] = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()

    response = await client.post("/api/v1/bookings", json=payload, headers=auth())

    # BookingService raises ValueError -> mapped to 422 by the app handler
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"


async def test_today_is_rejected(client, sample_venue, sample_event_type):
    payload = booking_payload(sample_venue.id, sample_event_type.id)
    payload["date"] = datetime.date.today().isoformat()

    response = await client.post("/api/v1/bookings", json=payload, headers=auth())

    assert response.status_code == 422


async def test_short_name_is_rejected_before_reaching_the_service(
    client, sample_venue, sample_event_type
):
    payload = booking_payload(sample_venue.id, sample_event_type.id)
    payload["client_name"] = "Ab"

    response = await client.post("/api/v1/bookings", json=payload, headers=auth())

    assert response.status_code == 422


async def test_unknown_venue_is_404(client, sample_event_type):
    response = await client.post(
        "/api/v1/bookings",
        json=booking_payload(4242, sample_event_type.id),
        headers=auth(),
    )

    assert response.status_code == 404


# ---------------------------------------------------------------------------
# My bookings
# ---------------------------------------------------------------------------

async def test_bookings_are_scoped_to_the_caller(
    client, sample_venue, sample_event_type
):
    created = await client.post(
        "/api/v1/bookings",
        json=booking_payload(sample_venue.id, sample_event_type.id),
        headers=auth(),
    )
    booking_id = created.json()["id"]

    others_headers = auth(build_init_data(telegram_id=424242))
    listing = await client.get("/api/v1/bookings", headers=others_headers)
    detail = await client.get(f"/api/v1/bookings/{booking_id}", headers=others_headers)

    assert listing.json() == []
    assert detail.status_code == 404


async def test_booking_detail_hides_internal_admin_notes(
    client, session, sample_venue, sample_event_type
):
    created = await client.post(
        "/api/v1/bookings",
        json=booking_payload(sample_venue.id, sample_event_type.id),
        headers=auth(),
    )
    booking_id = created.json()["id"]

    from src.services.booking_service import BookingService

    service = BookingService(session)
    await service.add_admin_note(booking_id, "Internal: client haggled on price", 111)
    await service.add_client_visible_message(booking_id, "Rahmat, tez orada bog'lanamiz", 111)
    await session.commit()

    response = await client.get(f"/api/v1/bookings/{booking_id}", headers=auth())

    texts = [m["text"] for m in response.json()["messages"]]
    assert texts == ["Rahmat, tez orada bog'lanamiz"]
    assert all("Internal" not in t for t in texts)


async def test_detail_exposes_available_actions(
    client, sample_venue, sample_event_type
):
    created = await client.post(
        "/api/v1/bookings",
        json=booking_payload(sample_venue.id, sample_event_type.id),
        headers=auth(),
    )

    detail = await client.get(f"/api/v1/bookings/{created.json()['id']}", headers=auth())

    body = detail.json()
    # a fresh HELD booking can do both
    assert body["can_submit_deposit"] is True
    assert body["can_request_cancellation"] is True
    assert body["venue"]["name"] == sample_venue.name


# ---------------------------------------------------------------------------
# Media proxy authorisation
# ---------------------------------------------------------------------------

async def test_media_refuses_a_file_ref_nobody_owns(client):
    response = await client.get("/api/v1/media/AgACAgIAAx0-not-ours", headers=auth())

    assert response.status_code == 403


async def test_media_refuses_another_clients_deposit_proof(
    client, session, sample_venue, sample_event_type
):
    session.add(
        Booking(
            venue_id=sample_venue.id,
            event_type_id=sample_event_type.id,
            date=datetime.date.today() + datetime.timedelta(days=40),
            status=BookingStatus.DEPOSIT_SUBMITTED,
            client_name="Other Person",
            client_phone="+998905555555",
            client_telegram_id=777777,
            deposit_proof_file_id="AgACAgIAAx0-someone-elses-receipt",
        )
    )
    await session.commit()

    response = await client.get(
        "/api/v1/media/AgACAgIAAx0-someone-elses-receipt", headers=auth()
    )

    assert response.status_code == 403


# ---------------------------------------------------------------------------
# Waitlist
# ---------------------------------------------------------------------------

async def _take_the_date(session, venue, event_type, day):
    session.add(
        Booking(
            venue_id=venue.id,
            event_type_id=event_type.id,
            date=day,
            status=BookingStatus.BOOKED,
            client_name="Someone Else",
            client_phone="+998900000000",
        )
    )
    await session.commit()


async def test_join_waitlist_for_a_taken_date(
    client, session, sample_venue, sample_event_type
):
    day = datetime.date.today() + datetime.timedelta(days=70)
    await _take_the_date(session, sample_venue, sample_event_type, day)
    venue_name = sample_venue.name

    # Clear the identity map so the venue is NOT already cached. Without this
    # the response serialises from cache and the test passes even when the
    # relationship is unloaded — which is exactly how a real 500 slipped past.
    session.expunge_all()

    response = await client.post(
        "/api/v1/waitlist",
        json={"venue_id": sample_venue.id, "date": day.isoformat(), "guest_count": 200},
        headers=auth(),
    )

    assert response.status_code == 201
    assert response.json()["status"] == "ACTIVE"
    assert response.json()["venue_name"] == venue_name


async def test_cannot_join_waitlist_for_a_free_date(client, sample_venue):
    response = await client.post(
        "/api/v1/waitlist",
        json={"venue_id": sample_venue.id, "date": future(71)},
        headers=auth(),
    )

    # Nothing to wait for — the client should just book it.
    assert response.status_code == 409


async def test_joining_the_waitlist_twice_is_harmless(
    client, session, sample_venue, sample_event_type
):
    day = datetime.date.today() + datetime.timedelta(days=72)
    await _take_the_date(session, sample_venue, sample_event_type, day)
    payload = {"venue_id": sample_venue.id, "date": day.isoformat()}

    first = await client.post("/api/v1/waitlist", json=payload, headers=auth())
    second = await client.post("/api/v1/waitlist", json=payload, headers=auth())
    listing = await client.get("/api/v1/waitlist", headers=auth())

    assert first.json()["id"] == second.json()["id"]
    assert len(listing.json()) == 1


async def test_waitlist_is_scoped_to_the_caller(
    client, session, sample_venue, sample_event_type
):
    day = datetime.date.today() + datetime.timedelta(days=73)
    await _take_the_date(session, sample_venue, sample_event_type, day)
    created = await client.post(
        "/api/v1/waitlist",
        json={"venue_id": sample_venue.id, "date": day.isoformat()},
        headers=auth(),
    )
    entry_id = created.json()["id"]

    others = auth(build_init_data(telegram_id=808080))
    listing = await client.get("/api/v1/waitlist", headers=others)
    delete = await client.delete(f"/api/v1/waitlist/{entry_id}", headers=others)

    assert listing.json() == []
    # Deleting someone else's entry must not succeed.
    assert delete.status_code == 422


async def test_leave_waitlist(client, session, sample_venue, sample_event_type):
    day = datetime.date.today() + datetime.timedelta(days=74)
    await _take_the_date(session, sample_venue, sample_event_type, day)
    created = await client.post(
        "/api/v1/waitlist",
        json={"venue_id": sample_venue.id, "date": day.isoformat()},
        headers=auth(),
    )

    delete = await client.delete(f"/api/v1/waitlist/{created.json()['id']}", headers=auth())
    listing = await client.get("/api/v1/waitlist", headers=auth())

    assert delete.status_code == 204
    assert listing.json() == []


async def test_waitlist_requires_auth(client):
    assert (await client.get("/api/v1/waitlist")).status_code == 401
