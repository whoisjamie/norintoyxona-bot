"""add reschedule cancellation and reminder fields

Revision ID: b6d4f0a2c9e1
Revises: 9f2a7c1b4d30
Create Date: 2026-06-13 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b6d4f0a2c9e1"
down_revision: Union[str, None] = "9f2a7c1b4d30"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


OLD_ACTIVE_STATUS_SQL = "status IN ('HELD', 'DEPOSIT_PENDING', 'DEPOSIT_SUBMITTED', 'BOOKED')"
NEW_ACTIVE_STATUS_SQL = "status IN ('HELD', 'DEPOSIT_PENDING', 'DEPOSIT_SUBMITTED', 'CANCELLATION_REQUESTED', 'BOOKED')"


def upgrade() -> None:
    op.add_column("bookings", sa.Column("cancellation_requested_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bookings", sa.Column("cancellation_request_reason", sa.Text(), nullable=True))
    op.add_column("bookings", sa.Column("cancellation_requested_from_status", sa.String(length=30), nullable=True))
    op.add_column("bookings", sa.Column("cancellation_rejected_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bookings", sa.Column("rescheduled_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bookings", sa.Column("rescheduled_from_date", sa.Date(), nullable=True))
    op.add_column("bookings", sa.Column("reschedule_reason", sa.Text(), nullable=True))
    op.add_column("bookings", sa.Column("deposit_reminder_12h_sent_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bookings", sa.Column("deposit_reminder_2h_sent_at", sa.DateTime(timezone=True), nullable=True))

    op.drop_index("uq_bookings_active_venue_date", table_name="bookings", postgresql_where=sa.text(OLD_ACTIVE_STATUS_SQL))
    op.create_index(
        "uq_bookings_active_venue_date",
        "bookings",
        ["venue_id", "date"],
        unique=True,
        postgresql_where=sa.text(NEW_ACTIVE_STATUS_SQL),
    )


def downgrade() -> None:
    op.drop_index("uq_bookings_active_venue_date", table_name="bookings", postgresql_where=sa.text(NEW_ACTIVE_STATUS_SQL))
    op.create_index(
        "uq_bookings_active_venue_date",
        "bookings",
        ["venue_id", "date"],
        unique=True,
        postgresql_where=sa.text(OLD_ACTIVE_STATUS_SQL),
    )

    op.drop_column("bookings", "deposit_reminder_2h_sent_at")
    op.drop_column("bookings", "deposit_reminder_12h_sent_at")
    op.drop_column("bookings", "reschedule_reason")
    op.drop_column("bookings", "rescheduled_from_date")
    op.drop_column("bookings", "rescheduled_at")
    op.drop_column("bookings", "cancellation_rejected_at")
    op.drop_column("bookings", "cancellation_requested_from_status")
    op.drop_column("bookings", "cancellation_request_reason")
    op.drop_column("bookings", "cancellation_requested_at")
