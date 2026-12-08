"""add venue pricing

Revision ID: e5a1c9d7b3f4
Revises: d3e8f1a4b7c6
Create Date: 2026-08-08 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e5a1c9d7b3f4"
down_revision: Union[str, None] = "d3e8f1a4b7c6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Nullable: an existing venue has no price until the owner sets one, and
    # every surface treats "no price" as "ask us" rather than showing zero.
    op.add_column("venues", sa.Column("price_per_guest", sa.Integer(), nullable=True))
    op.add_column("venues", sa.Column("min_total", sa.Integer(), nullable=True))

    op.add_column("bookings", sa.Column("quoted_price_per_guest", sa.Integer(), nullable=True))
    op.add_column("bookings", sa.Column("quoted_total", sa.Integer(), nullable=True))

    op.create_table(
        "venue_price_rules",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("venue_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("weekdays", sa.String(length=20), nullable=True),
        sa.Column("date_from", sa.Date(), nullable=True),
        sa.Column("date_to", sa.Date(), nullable=True),
        sa.Column("price_per_guest", sa.Integer(), nullable=False),
        sa.Column("min_total", sa.Integer(), nullable=True),
        sa.Column("priority", sa.Integer(), server_default="0", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["venue_id"], ["venues.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    # Quotes resolve rules by venue, then filter active and order by priority.
    op.create_index(
        "ix_venue_price_rules_venue_active",
        "venue_price_rules",
        ["venue_id", "is_active", "priority"],
    )


def downgrade() -> None:
    op.drop_index("ix_venue_price_rules_venue_active", table_name="venue_price_rules")
    op.drop_table("venue_price_rules")
    op.drop_column("bookings", "quoted_total")
    op.drop_column("bookings", "quoted_price_per_guest")
    op.drop_column("venues", "min_total")
    op.drop_column("venues", "price_per_guest")
