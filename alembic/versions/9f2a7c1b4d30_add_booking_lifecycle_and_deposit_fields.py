"""add booking lifecycle and deposit fields

Revision ID: 9f2a7c1b4d30
Revises: 7890abcdef12
Create Date: 2026-06-13 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "9f2a7c1b4d30"
down_revision: Union[str, None] = "7890abcdef12"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


ACTIVE_STATUS_SQL = "status IN ('HELD', 'DEPOSIT_PENDING', 'DEPOSIT_SUBMITTED', 'BOOKED')"


def upgrade() -> None:
    op.add_column("venues", sa.Column("deposit_card_number", sa.String(length=64), nullable=True))
    op.add_column("venues", sa.Column("deposit_receiver_name", sa.String(length=100), nullable=True))
    op.add_column("venues", sa.Column("recommended_deposit_amount", sa.Integer(), nullable=True))
    op.add_column(
        "venues",
        sa.Column("deposit_deadline_hours", sa.Integer(), server_default="24", nullable=False),
    )

    op.add_column("bookings", sa.Column("admin_notes", sa.Text(), nullable=True))
    op.add_column("bookings", sa.Column("client_visible_notes", sa.Text(), nullable=True))
    op.add_column("bookings", sa.Column("decline_reason", sa.Text(), nullable=True))
    op.add_column("bookings", sa.Column("cancel_reason", sa.Text(), nullable=True))
    op.add_column(
        "bookings",
        sa.Column("requested_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.add_column("bookings", sa.Column("hold_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bookings", sa.Column("deposit_requested_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bookings", sa.Column("deposit_deadline_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bookings", sa.Column("deposit_submitted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bookings", sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bookings", sa.Column("declined_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bookings", sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bookings", sa.Column("expired_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bookings", sa.Column("deposit_method", sa.String(length=30), nullable=True))
    op.add_column(
        "bookings",
        sa.Column("deposit_status", sa.String(length=30), server_default="NOT_REQUESTED", nullable=False),
    )
    op.add_column("bookings", sa.Column("deposit_amount", sa.Integer(), nullable=True))
    op.add_column("bookings", sa.Column("deposit_proof_file_id", sa.String(length=255), nullable=True))
    op.add_column("bookings", sa.Column("deposit_rejection_reason", sa.Text(), nullable=True))

    op.execute("UPDATE bookings SET status = 'HELD' WHERE status = 'PENDING'")

    op.create_index("ix_bookings_date", "bookings", ["date"])
    op.create_index("ix_bookings_status", "bookings", ["status"])
    op.create_index("ix_bookings_client_telegram_id", "bookings", ["client_telegram_id"])
    op.create_index("ix_bookings_venue_date", "bookings", ["venue_id", "date"])
    op.create_index(
        "uq_bookings_active_venue_date",
        "bookings",
        ["venue_id", "date"],
        unique=True,
        postgresql_where=sa.text(ACTIVE_STATUS_SQL),
    )


def downgrade() -> None:
    op.drop_index("uq_bookings_active_venue_date", table_name="bookings", postgresql_where=sa.text(ACTIVE_STATUS_SQL))
    op.drop_index("ix_bookings_venue_date", table_name="bookings")
    op.drop_index("ix_bookings_client_telegram_id", table_name="bookings")
    op.drop_index("ix_bookings_status", table_name="bookings")
    op.drop_index("ix_bookings_date", table_name="bookings")

    op.drop_column("bookings", "deposit_rejection_reason")
    op.drop_column("bookings", "deposit_proof_file_id")
    op.drop_column("bookings", "deposit_amount")
    op.drop_column("bookings", "deposit_status")
    op.drop_column("bookings", "deposit_method")
    op.drop_column("bookings", "expired_at")
    op.drop_column("bookings", "cancelled_at")
    op.drop_column("bookings", "declined_at")
    op.drop_column("bookings", "confirmed_at")
    op.drop_column("bookings", "deposit_submitted_at")
    op.drop_column("bookings", "deposit_deadline_at")
    op.drop_column("bookings", "deposit_requested_at")
    op.drop_column("bookings", "hold_expires_at")
    op.drop_column("bookings", "requested_at")
    op.drop_column("bookings", "cancel_reason")
    op.drop_column("bookings", "decline_reason")
    op.drop_column("bookings", "client_visible_notes")
    op.drop_column("bookings", "admin_notes")

    op.drop_column("venues", "deposit_deadline_hours")
    op.drop_column("venues", "recommended_deposit_amount")
    op.drop_column("venues", "deposit_receiver_name")
    op.drop_column("venues", "deposit_card_number")
