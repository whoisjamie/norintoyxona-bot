"""add waitlist entries

Revision ID: d3e8f1a4b7c6
Revises: c7b4a9e3d2f0
Create Date: 2026-08-08 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d3e8f1a4b7c6"
down_revision: Union[str, None] = "c7b4a9e3d2f0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "waitlist_entries",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("venue_id", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("client_telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("client_name", sa.String(length=100), nullable=True),
        sa.Column("client_phone", sa.String(length=32), nullable=True),
        sa.Column("guest_count", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="ACTIVE", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("notified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("converted_booking_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["venue_id"], ["venues.id"]),
        sa.ForeignKeyConstraint(["converted_booking_id"], ["bookings.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )

    # The sweeper scans open entries by date; clients list their own entries.
    op.create_index(
        "ix_waitlist_venue_date_status",
        "waitlist_entries",
        ["venue_id", "date", "status"],
    )
    op.create_index(
        "ix_waitlist_client_telegram_id",
        "waitlist_entries",
        ["client_telegram_id"],
    )

    # One open entry per client, venue and date. Without this, tapping "join"
    # twice would produce duplicate rows and duplicate notifications.
    op.create_index(
        "uq_waitlist_open_client_venue_date",
        "waitlist_entries",
        ["venue_id", "date", "client_telegram_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('ACTIVE', 'NOTIFIED')"),
    )


def downgrade() -> None:
    op.drop_index("uq_waitlist_open_client_venue_date", table_name="waitlist_entries")
    op.drop_index("ix_waitlist_client_telegram_id", table_name="waitlist_entries")
    op.drop_index("ix_waitlist_venue_date_status", table_name="waitlist_entries")
    op.drop_table("waitlist_entries")
