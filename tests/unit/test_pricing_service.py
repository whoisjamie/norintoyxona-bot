"""Pricing tests.

The rules that matter: the right price applies to the right date, a venue
without a price says so rather than showing zero, the advertised floor is
respected, and whatever the client was quoted is frozen onto their booking.
"""

import datetime

import pytest

from src.db.models import VenuePriceRule
from src.services.booking_service import BookingRequest, BookingService
from src.services.pricing_service import (
    PricingService,
    Quote,
    format_money_uz,
    parse_weekdays,
    rule_matches,
)

# 2026-09-05 is a Saturday, 2026-09-07 a Monday.
SATURDAY = datetime.date(2026, 9, 5)
MONDAY = datetime.date(2026, 9, 7)


def _rule(venue_id, **kw) -> VenuePriceRule:
    # is_active is set explicitly: SQLAlchemy applies column defaults at INSERT,
    # so an unsaved instance would otherwise have None here, which no row in
    # the database can ever hold (the column is NOT NULL DEFAULT true).
    return VenuePriceRule(
        venue_id=venue_id,
        name=kw.pop("name", "Rule"),
        price_per_guest=kw.pop("price_per_guest", 150_000),
        is_active=kw.pop("is_active", True),
        **kw,
    )


# ---------------------------------------------------------------------------
# Weekday parsing and matching
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "raw,expected",
    [
        (None, set()),
        ("", set()),
        ("   ", set()),
        ("6,7", {6, 7}),
        ("6, 7", {6, 7}),
        # Junk and out-of-range values are ignored rather than crashing a quote.
        ("6,rubbish,9,0,7", {6, 7}),
    ],
)
def test_parse_weekdays(raw, expected):
    assert parse_weekdays(raw) == expected


def test_rule_with_no_weekdays_applies_every_day():
    rule = _rule(1, weekdays=None)

    assert rule_matches(rule, SATURDAY)
    assert rule_matches(rule, MONDAY)


def test_weekday_rule_only_matches_those_days():
    rule = _rule(1, weekdays="6,7")

    assert rule_matches(rule, SATURDAY)
    assert not rule_matches(rule, MONDAY)


def test_season_window_is_inclusive():
    rule = _rule(1, date_from=datetime.date(2026, 9, 1), date_to=datetime.date(2026, 9, 30))

    assert rule_matches(rule, datetime.date(2026, 9, 1))
    assert rule_matches(rule, datetime.date(2026, 9, 30))
    assert not rule_matches(rule, datetime.date(2026, 8, 31))
    assert not rule_matches(rule, datetime.date(2026, 10, 1))


def test_weekday_and_season_must_both_match():
    """This combination is what expresses "Saturdays in wedding season"."""
    rule = _rule(
        1,
        weekdays="6",
        date_from=datetime.date(2026, 9, 1),
        date_to=datetime.date(2026, 9, 30),
    )

    assert rule_matches(rule, SATURDAY)
    # A Saturday outside the season does not match.
    assert not rule_matches(rule, datetime.date(2026, 10, 3))
    # A weekday inside the season does not match.
    assert not rule_matches(rule, MONDAY)


def test_inactive_rules_never_match():
    rule = _rule(1, is_active=False)

    assert not rule_matches(rule, SATURDAY)


# ---------------------------------------------------------------------------
# Quoting
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_venue_without_a_price_has_no_quote(session, sample_venue):
    """"Ask us" is honest; a zero would be a lie."""
    quote = await PricingService(session).quote(sample_venue, MONDAY, 200)

    assert quote is None


@pytest.mark.asyncio
async def test_base_price_quote(session, sample_venue):
    sample_venue.price_per_guest = 100_000
    await session.commit()

    quote = await PricingService(session).quote(sample_venue, MONDAY, 250)

    assert quote == Quote(
        price_per_guest=100_000,
        guest_count=250,
        subtotal=25_000_000,
        min_total=None,
        total=25_000_000,
        rule_name=None,
    )


@pytest.mark.asyncio
async def test_weekend_rule_overrides_the_base_price(session, sample_venue):
    sample_venue.price_per_guest = 100_000
    session.add(_rule(sample_venue.id, name="Dam olish kunlari", weekdays="6,7", price_per_guest=150_000))
    await session.commit()
    service = PricingService(session)

    weekend = await service.quote(sample_venue, SATURDAY, 200)
    weekday = await service.quote(sample_venue, MONDAY, 200)

    assert weekend.price_per_guest == 150_000
    assert weekend.rule_name == "Dam olish kunlari"
    assert weekday.price_per_guest == 100_000
    assert weekday.rule_name is None


@pytest.mark.asyncio
async def test_highest_priority_rule_wins(session, sample_venue):
    """Overlapping rules must resolve deterministically, not by insertion order."""
    sample_venue.price_per_guest = 100_000
    session.add_all(
        [
            _rule(sample_venue.id, name="Weekend", weekdays="6,7", price_per_guest=150_000, priority=1),
            _rule(
                sample_venue.id,
                name="Peak season weekend",
                weekdays="6,7",
                date_from=datetime.date(2026, 9, 1),
                date_to=datetime.date(2026, 9, 30),
                price_per_guest=200_000,
                priority=10,
            ),
        ]
    )
    await session.commit()

    quote = await PricingService(session).quote(sample_venue, SATURDAY, 200)

    assert quote.price_per_guest == 200_000
    assert quote.rule_name == "Peak season weekend"


@pytest.mark.asyncio
async def test_minimum_total_lifts_a_small_party(session, sample_venue):
    """The advertised floor: "paketlarimiz 30 000 000 so'mdan boshlanadi"."""
    sample_venue.price_per_guest = 100_000
    sample_venue.min_total = 30_000_000
    await session.commit()

    small = await PricingService(session).quote(sample_venue, MONDAY, 100)
    large = await PricingService(session).quote(sample_venue, MONDAY, 500)

    assert small.subtotal == 10_000_000
    assert small.total == 30_000_000
    assert small.min_applied is True

    assert large.total == 50_000_000
    assert large.min_applied is False


@pytest.mark.asyncio
async def test_quote_without_guest_count_still_gives_a_per_guest_price(
    session, sample_venue
):
    """Venue cards show "from X per guest" before any party size is known."""
    sample_venue.price_per_guest = 100_000
    await session.commit()

    quote = await PricingService(session).quote(sample_venue, MONDAY)

    assert quote.price_per_guest == 100_000
    assert quote.total is None
    assert quote.min_applied is False


# ---------------------------------------------------------------------------
# Freezing the quote onto the booking
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_booking_records_the_quoted_price(
    session, sample_venue, sample_event_type
):
    sample_venue.price_per_guest = 120_000
    await session.commit()
    day = datetime.date.today() + datetime.timedelta(days=45)

    booking = await BookingService(session).create_soft_hold(
        BookingRequest(
            venue_id=sample_venue.id,
            event_type_id=sample_event_type.id,
            date=day,
            client_name="Aziza",
            client_phone="+998901112233",
            guest_count=300,
            client_telegram_id=5001,
        )
    )
    await session.commit()

    assert booking.quoted_price_per_guest == 120_000
    assert booking.quoted_total == 36_000_000


@pytest.mark.asyncio
async def test_changing_the_venue_price_does_not_rewrite_past_bookings(
    session, sample_venue, sample_event_type
):
    """The number the client agreed to must survive a price rise."""
    sample_venue.price_per_guest = 120_000
    await session.commit()
    day = datetime.date.today() + datetime.timedelta(days=46)

    booking = await BookingService(session).create_soft_hold(
        BookingRequest(
            venue_id=sample_venue.id,
            event_type_id=sample_event_type.id,
            date=day,
            client_name="Aziza",
            client_phone="+998901112233",
            guest_count=200,
            client_telegram_id=5002,
        )
    )
    await session.commit()

    sample_venue.price_per_guest = 200_000
    await session.commit()
    await session.refresh(booking)

    assert booking.quoted_price_per_guest == 120_000
    assert booking.quoted_total == 24_000_000


@pytest.mark.asyncio
async def test_booking_a_venue_without_a_price_leaves_the_quote_empty(
    session, sample_venue, sample_event_type
):
    day = datetime.date.today() + datetime.timedelta(days=47)

    booking = await BookingService(session).create_soft_hold(
        BookingRequest(
            venue_id=sample_venue.id,
            event_type_id=sample_event_type.id,
            date=day,
            client_name="Aziza",
            client_phone="+998901112233",
            guest_count=200,
            client_telegram_id=5003,
        )
    )
    await session.commit()

    assert booking.quoted_price_per_guest is None
    assert booking.quoted_total is None


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "amount,expected",
    [
        (None, "Ko'rsatilmagan"),
        (0, "Ko'rsatilmagan"),
        (150_000, "150 000 so'm"),
        (36_000_000, "36 000 000 so'm"),
    ],
)
def test_format_money_uz(amount, expected):
    assert format_money_uz(amount) == expected
