"""Tests for the admin dashboard API.

Covers the authorisation boundary (who may call what) and that mutations
produce the same domain transitions and audit rows as the bot handlers.
"""

import datetime

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from src.api.config import ApiSettings, get_settings
from src.api.deps import get_session
from src.api.main import create_app
from src.db.enums import BookingStatus, DepositStatus
from src.db.models import Admin, AdminActionAuditLog, Booking
from tests.unit.test_telegram_auth import (
    BOT_TOKEN,
    TEST_SECRET,
    build_login_payload,
)

OWNER_ID = 111000
MANAGER_ID = 222000
OUTSIDER_ID = 333000


@pytest.fixture
def api_settings() -> ApiSettings:
    return ApiSettings(
        bot_token=BOT_TOKEN,
        jwt_secret=TEST_SECRET,
        cors_origins="https://admin.example.com",
        debug=True,
    )


@pytest_asyncio.fixture
async def admins(session):
    session.add_all(
        [
            Admin(user_id=OWNER_ID, role="owner"),
            Admin(user_id=MANAGER_ID, role="manager"),
        ]
    )
    await session.commit()


@pytest_asyncio.fixture
async def client(session, api_settings, admins) -> AsyncClient:
    app = create_app(api_settings)
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_settings] = lambda: api_settings
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


async def login(client: AsyncClient, telegram_id: int) -> str:
    response = await client.post(
        "/api/v1/admin/auth/telegram", json=build_login_payload(telegram_id=telegram_id)
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def booking(session, sample_venue, sample_event_type) -> Booking:
    row = Booking(
        venue_id=sample_venue.id,
        event_type_id=sample_event_type.id,
        date=datetime.date.today() + datetime.timedelta(days=60),
        status=BookingStatus.HELD,
        client_name="Aziza Yusupova",
        client_phone="+998901112233",
        guest_count=250,
        client_telegram_id=987654,
        hold_expires_at=datetime.datetime.now(datetime.timezone.utc)
        + datetime.timedelta(hours=24),
        deposit_status=DepositStatus.NOT_REQUESTED,
    )
    session.add(row)
    await session.commit()
    return row


# ---------------------------------------------------------------------------
# Authentication and authorisation
# ---------------------------------------------------------------------------

async def test_login_issues_a_token_for_a_known_admin(client):
    response = await client.post(
        "/api/v1/admin/auth/telegram", json=build_login_payload(telegram_id=OWNER_ID)
    )

    assert response.status_code == 200
    assert response.json()["role"] == "owner"
    assert response.json()["access_token"]


async def test_login_refuses_someone_who_is_not_an_admin(client):
    response = await client.post(
        "/api/v1/admin/auth/telegram", json=build_login_payload(telegram_id=OUTSIDER_ID)
    )

    assert response.status_code == 403


async def test_login_refuses_a_forged_payload(client):
    payload = build_login_payload(telegram_id=OWNER_ID)
    payload["hash"] = "0" * 64

    response = await client.post("/api/v1/admin/auth/telegram", json=payload)

    assert response.status_code == 401


async def test_login_refuses_someone_elses_id_on_a_valid_signature(client):
    """Swapping the id after signing must not grant access."""
    payload = build_login_payload(telegram_id=OUTSIDER_ID)
    payload["id"] = str(OWNER_ID)

    response = await client.post("/api/v1/admin/auth/telegram", json=payload)

    assert response.status_code == 401


@pytest.mark.parametrize(
    "path", ["/api/v1/admin/me", "/api/v1/admin/bookings", "/api/v1/admin/stats"]
)
async def test_admin_endpoints_reject_missing_token(client, path):
    assert (await client.get(path)).status_code == 401


async def test_admin_endpoints_reject_a_mini_app_init_data_token(client):
    """initData is for clients; it must not open admin endpoints."""
    from tests.unit.test_telegram_auth import build_init_data

    response = await client.get(
        "/api/v1/admin/bookings",
        headers={"Authorization": f"tma {build_init_data(OWNER_ID)}"},
    )

    assert response.status_code == 401


async def test_revoking_an_admin_invalidates_their_existing_token(client, session):
    """Role and membership are re-read per request, not trusted from the token."""
    token = await login(client, MANAGER_ID)
    assert (await client.get("/api/v1/admin/me", headers=bearer(token))).status_code == 200

    admin = await session.get(Admin, MANAGER_ID)
    await session.delete(admin)
    await session.commit()

    assert (await client.get("/api/v1/admin/me", headers=bearer(token))).status_code == 403


async def test_owner_only_endpoints_refuse_a_manager(client, sample_venue):
    manager = bearer(await login(client, MANAGER_ID))

    export = await client.get("/api/v1/admin/export.csv", headers=manager)
    venue_edit = await client.patch(
        f"/api/v1/admin/venues/{sample_venue.id}",
        json={"recommended_deposit_amount": 2_000_000},
        headers=manager,
    )

    assert export.status_code == 403
    assert venue_edit.status_code == 403


async def test_owner_may_use_owner_only_endpoints(client, sample_venue):
    owner = bearer(await login(client, OWNER_ID))

    export = await client.get("/api/v1/admin/export.csv", headers=owner)
    venue_edit = await client.patch(
        f"/api/v1/admin/venues/{sample_venue.id}",
        json={"recommended_deposit_amount": 2_000_000},
        headers=owner,
    )

    assert export.status_code == 200
    assert venue_edit.status_code == 200
    assert venue_edit.json()["recommended_deposit_amount"] == 2_000_000


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------

async def test_booking_list_filters_and_paginates(client, booking):
    owner = bearer(await login(client, OWNER_ID))

    all_rows = await client.get("/api/v1/admin/bookings", headers=owner)
    by_status = await client.get(
        "/api/v1/admin/bookings", params={"status": "BOOKED"}, headers=owner
    )
    by_name = await client.get(
        "/api/v1/admin/bookings", params={"q": "aziza"}, headers=owner
    )

    assert all_rows.json()["total"] == 1
    assert all_rows.json()["items"][0]["client_name"] == "Aziza Yusupova"
    assert by_status.json()["total"] == 0
    assert by_name.json()["total"] == 1


async def test_booking_detail_exposes_internal_notes_and_audit(client, session, booking):
    owner = bearer(await login(client, OWNER_ID))
    from src.services.booking_service import BookingService

    await BookingService(session).add_admin_note(booking.id, "Internal: haggled hard", OWNER_ID)
    await session.commit()

    response = await client.get(f"/api/v1/admin/bookings/{booking.id}", headers=owner)

    body = response.json()
    assert response.status_code == 200
    # Unlike the client view, admins see notes marked internal.
    assert any("Internal" in n["text"] for n in body["notes"])
    assert body["client_phone"] == "+998901112233"


async def test_stats_and_calendar(client, booking):
    owner = bearer(await login(client, OWNER_ID))

    stats = await client.get("/api/v1/admin/stats", headers=owner)
    calendar = await client.get(
        "/api/v1/admin/calendar",
        params={"year": booking.date.year, "month": booking.date.month},
        headers=owner,
    )

    assert stats.json()["by_status"][BookingStatus.HELD] == 1
    assert stats.json()["needs_action"] == 1
    days = calendar.json()["days"]
    assert [d["date"] for d in days] == [booking.date.isoformat()]
    assert days[0]["status_label"] == "Vaqtincha band"


# ---------------------------------------------------------------------------
# Mutations
# ---------------------------------------------------------------------------

async def test_confirm_requests_a_deposit_and_writes_an_audit_row(client, session, booking):
    owner = bearer(await login(client, OWNER_ID))

    response = await client.post(
        f"/api/v1/admin/bookings/{booking.id}/confirm", headers=owner
    )

    assert response.status_code == 200
    assert response.json()["status"] == BookingStatus.DEPOSIT_PENDING

    await session.refresh(booking)
    assert booking.deposit_status == DepositStatus.PENDING
    assert booking.deposit_deadline_at is not None

    logs = list(
        await session.scalars(
            AdminActionAuditLog.__table__.select().where(
                AdminActionAuditLog.booking_id == booking.id
            )
        )
    )
    assert logs, "admin action must be audited"


async def test_full_approval_flow_reaches_booked(client, session, booking):
    owner = bearer(await login(client, OWNER_ID))

    await client.post(f"/api/v1/admin/bookings/{booking.id}/confirm", headers=owner)
    approve = await client.post(
        f"/api/v1/admin/bookings/{booking.id}/deposit/approve", headers=owner
    )

    assert approve.json()["status"] == BookingStatus.BOOKED
    await session.refresh(booking)
    assert booking.confirmed_at is not None
    assert booking.hold_expires_at is None


async def test_cancel_requires_a_reason(client, booking):
    owner = bearer(await login(client, OWNER_ID))

    without = await client.post(
        f"/api/v1/admin/bookings/{booking.id}/cancel", json={"reason": "  "}, headers=owner
    )
    with_reason = await client.post(
        f"/api/v1/admin/bookings/{booking.id}/cancel",
        json={"reason": "Mijoz rejasini o'zgartirdi"},
        headers=owner,
    )

    assert without.status_code == 422
    assert with_reason.json()["status"] == BookingStatus.CANCELLED


async def test_reschedule_to_a_taken_date_conflicts(
    client, session, booking, sample_venue, sample_event_type
):
    owner = bearer(await login(client, OWNER_ID))
    taken = datetime.date.today() + datetime.timedelta(days=90)
    session.add(
        Booking(
            venue_id=sample_venue.id,
            event_type_id=sample_event_type.id,
            date=taken,
            status=BookingStatus.BOOKED,
            client_name="Someone Else",
            client_phone="+998900000000",
        )
    )
    await session.commit()

    response = await client.post(
        f"/api/v1/admin/bookings/{booking.id}/reschedule",
        json={"date": taken.isoformat(), "reason": "Mijoz so'radi"},
        headers=owner,
    )

    assert response.status_code == 409
    assert response.json()["code"] == "date_taken"


async def test_reschedule_to_a_free_date_succeeds(client, session, booking):
    owner = bearer(await login(client, OWNER_ID))
    new_date = datetime.date.today() + datetime.timedelta(days=100)

    response = await client.post(
        f"/api/v1/admin/bookings/{booking.id}/reschedule",
        json={"date": new_date.isoformat(), "reason": "Mijoz so'radi"},
        headers=owner,
    )

    assert response.json()["date"] == new_date.isoformat()
    await session.refresh(booking)
    assert booking.rescheduled_from_date is not None


async def test_invalid_transition_is_409_not_500(client, booking):
    """Approving a deposit that was never submitted is a conflict, not a crash."""
    owner = bearer(await login(client, OWNER_ID))
    await client.post(
        f"/api/v1/admin/bookings/{booking.id}/cancel",
        json={"reason": "Bekor qilindi"},
        headers=owner,
    )

    response = await client.post(
        f"/api/v1/admin/bookings/{booking.id}/deposit/approve", headers=owner
    )

    assert response.status_code == 409
    assert response.json()["code"] == "invalid_transition"


async def test_client_message_is_visible_but_admin_note_is_not(client, booking):
    owner = bearer(await login(client, OWNER_ID))

    await client.post(
        f"/api/v1/admin/bookings/{booking.id}/notes",
        json={"text": "Internal reminder"},
        headers=owner,
    )
    detail = await client.post(
        f"/api/v1/admin/bookings/{booking.id}/client-message",
        json={"text": "Rahmat, tez orada bog'lanamiz"},
        headers=owner,
    )

    notes = {n["text"]: n["visible_to_client"] for n in detail.json()["notes"]}
    assert notes["Internal reminder"] is False
    assert notes["Rahmat, tez orada bog'lanamiz"] is True


async def test_manager_can_perform_normal_booking_actions(client, booking):
    """Only export and venue edits are owner-gated; day-to-day work is not."""
    manager = bearer(await login(client, MANAGER_ID))

    response = await client.post(
        f"/api/v1/admin/bookings/{booking.id}/confirm", headers=manager
    )

    assert response.status_code == 200


# ---------------------------------------------------------------------------
# Pricing
# ---------------------------------------------------------------------------

async def test_owner_can_set_venue_price(client, sample_venue, session):
    owner = bearer(await login(client, OWNER_ID))

    response = await client.patch(
        f"/api/v1/admin/venues/{sample_venue.id}",
        json={"price_per_guest": 150_000, "min_total": 30_000_000},
        headers=owner,
    )

    assert response.status_code == 200
    assert response.json()["price_per_guest"] == 150_000
    assert response.json()["min_total"] == 30_000_000


async def test_manager_cannot_set_venue_price(client, sample_venue):
    manager = bearer(await login(client, MANAGER_ID))

    response = await client.patch(
        f"/api/v1/admin/venues/{sample_venue.id}",
        json={"price_per_guest": 1},
        headers=manager,
    )

    assert response.status_code == 403


async def test_price_rule_lifecycle(client, sample_venue):
    owner = bearer(await login(client, OWNER_ID))

    created = await client.post(
        f"/api/v1/admin/venues/{sample_venue.id}/price-rules",
        json={
            "name": "Dam olish kunlari",
            "weekdays": "6,7",
            "price_per_guest": 200_000,
            "priority": 10,
        },
        headers=owner,
    )
    listed = await client.get(
        f"/api/v1/admin/venues/{sample_venue.id}/price-rules", headers=owner
    )
    deleted = await client.delete(
        f"/api/v1/admin/venues/{sample_venue.id}/price-rules/{created.json()['id']}",
        headers=owner,
    )
    after = await client.get(
        f"/api/v1/admin/venues/{sample_venue.id}/price-rules", headers=owner
    )

    assert created.status_code == 201
    assert created.json()["weekdays"] == "6,7"
    assert len(listed.json()) == 1
    assert deleted.status_code == 204
    assert after.json() == []


async def test_price_rule_rejects_an_inverted_date_window(client, sample_venue):
    owner = bearer(await login(client, OWNER_ID))

    response = await client.post(
        f"/api/v1/admin/venues/{sample_venue.id}/price-rules",
        json={
            "name": "Bad window",
            "price_per_guest": 100_000,
            "date_from": "2026-10-01",
            "date_to": "2026-09-01",
        },
        headers=owner,
    )

    assert response.status_code == 422


async def test_manager_cannot_create_price_rules(client, sample_venue):
    manager = bearer(await login(client, MANAGER_ID))

    response = await client.post(
        f"/api/v1/admin/venues/{sample_venue.id}/price-rules",
        json={"name": "x", "price_per_guest": 1},
        headers=manager,
    )

    assert response.status_code == 403
