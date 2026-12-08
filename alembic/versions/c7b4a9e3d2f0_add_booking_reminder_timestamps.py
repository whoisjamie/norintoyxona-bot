"""add booking reminder timestamps

Revision ID: c7b4a9e3d2f0
Revises: a2c5d8e7f9b1
Create Date: 2026-06-14 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c7b4a9e3d2f0"
down_revision: Union[str, None] = "a2c5d8e7f9b1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("bookings", sa.Column("admin_review_reminder_sent_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bookings", sa.Column("hold_expiring_reminder_sent_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bookings", sa.Column("deposit_proof_reminder_sent_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bookings", sa.Column("event_reminder_week_sent_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bookings", sa.Column("event_reminder_tomorrow_sent_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("bookings", "event_reminder_tomorrow_sent_at")
    op.drop_column("bookings", "event_reminder_week_sent_at")
    op.drop_column("bookings", "deposit_proof_reminder_sent_at")
    op.drop_column("bookings", "hold_expiring_reminder_sent_at")
    op.drop_column("bookings", "admin_review_reminder_sent_at")
