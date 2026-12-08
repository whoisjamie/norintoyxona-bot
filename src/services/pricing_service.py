"""Venue pricing.

Prices are per guest because that is how Uzbek wedding venues quote — catering
dominates the cost — with an optional minimum total so a venue can advertise a
floor ("paketlarimiz N so'mdan boshlanadi") without a second concept:

    total = max(guests * price_per_guest, min_total)

A quote is an estimate, not a contract. It is shown to set expectations and
stop clients having to phone just to ask a price; the final figure is still
agreed with the manager. Whatever the client was shown is frozen onto the
booking so a later price change never rewrites history.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import Venue, VenuePriceRule


@dataclass(frozen=True)
class Quote:
    """What a booking would cost, and how that number was reached."""

    price_per_guest: int
    guest_count: int | None
    #: guests * price_per_guest, before the minimum is applied.
    subtotal: int | None
    #: The venue's floor, if it has one.
    min_total: int | None
    #: What the client would actually pay.
    total: int | None
    #: Name of the rule that set the price, or None for the venue's base price.
    rule_name: str | None = None

    @property
    def min_applied(self) -> bool:
        """True when the floor, not the guest count, decided the total."""
        return (
            self.min_total is not None
            and self.subtotal is not None
            and self.min_total > self.subtotal
        )


def parse_weekdays(raw: str | None) -> set[int]:
    """Parse "6,7" into {6, 7}. Empty means the rule applies every day."""
    if not raw or not raw.strip():
        return set()
    days = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            day = int(part)
        except ValueError:
            continue
        if 1 <= day <= 7:
            days.add(day)
    return days


def rule_matches(rule: VenuePriceRule, date: datetime.date) -> bool:
    """Whether a rule applies to a date.

    A rule with both a weekday mask and a date window must satisfy both — that
    is what expresses "Saturdays during wedding season".
    """
    if not rule.is_active:
        return False
    if rule.date_from and date < rule.date_from:
        return False
    if rule.date_to and date > rule.date_to:
        return False

    weekdays = parse_weekdays(rule.weekdays)
    if weekdays and date.isoweekday() not in weekdays:
        return False
    return True


class PricingService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def quote(
        self,
        venue: Venue,
        date: datetime.date | None = None,
        guest_count: int | None = None,
    ) -> Quote | None:
        """Price a venue for a date and party size.

        Returns None when the venue has no price set — every surface reads that
        as "ask us" rather than displaying a misleading zero.
        """
        rule = await self._resolve_rule(venue.id, date) if date else None

        price_per_guest = rule.price_per_guest if rule else venue.price_per_guest
        if not price_per_guest:
            return None

        min_total = (rule.min_total if rule else None) or venue.min_total

        subtotal = price_per_guest * guest_count if guest_count else None
        total = subtotal
        if subtotal is not None and min_total:
            total = max(subtotal, min_total)

        return Quote(
            price_per_guest=price_per_guest,
            guest_count=guest_count,
            subtotal=subtotal,
            min_total=min_total,
            total=total,
            rule_name=rule.name if rule else None,
        )

    async def _resolve_rule(
        self, venue_id: int, date: datetime.date
    ) -> VenuePriceRule | None:
        """The highest-priority active rule matching this date, if any.

        Filtering happens in Python rather than SQL: a venue has a handful of
        rules, and weekday-mask matching is far clearer here than as a query.
        """
        result = await self.session.execute(
            select(VenuePriceRule)
            .where(
                VenuePriceRule.venue_id == venue_id,
                VenuePriceRule.is_active.is_(True),
            )
            .order_by(VenuePriceRule.priority.desc(), VenuePriceRule.id)
        )
        for rule in result.scalars().all():
            if rule_matches(rule, date):
                return rule
        return None

    async def list_rules(self, venue_id: int) -> list[VenuePriceRule]:
        result = await self.session.execute(
            select(VenuePriceRule)
            .where(VenuePriceRule.venue_id == venue_id)
            .order_by(VenuePriceRule.priority.desc(), VenuePriceRule.id)
        )
        return list(result.scalars().all())


def format_money_uz(amount: int | None) -> str:
    """Uzbek money formatting with space thousands separators."""
    if not amount:
        return "Ko'rsatilmagan"
    return f"{amount:,} so'm".replace(",", " ")
