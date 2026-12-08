"""add booking status history

Revision ID: d8c3a1f6b5e2
Revises: b6d4f0a2c9e1
Create Date: 2026-06-13 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d8c3a1f6b5e2"
down_revision: Union[str, None] = "b6d4f0a2c9e1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "booking_status_history",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("booking_id", sa.Integer(), nullable=False),
        sa.Column("from_status", sa.String(length=40), nullable=True),
        sa.Column("to_status", sa.String(length=40), nullable=True),
        sa.Column("action", sa.String(length=80), nullable=False),
        sa.Column("actor_type", sa.String(length=30), server_default="system", nullable=False),
        sa.Column("actor_telegram_id", sa.BigInteger(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("visible_to_client", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["booking_id"], ["bookings.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_booking_status_history_booking_id", "booking_status_history", ["booking_id"])
    op.create_index("ix_booking_status_history_created_at", "booking_status_history", ["created_at"])

    op.execute(
        """
        INSERT INTO booking_status_history
            (booking_id, from_status, to_status, action, actor_type, note, visible_to_client, created_at)
        SELECT
            id,
            NULL,
            status,
            'snapshot',
            'system',
            'Existing booking snapshot created during migration.',
            false,
            COALESCE(created_at, now())
        FROM bookings
        """
    )


def downgrade() -> None:
    op.drop_index("ix_booking_status_history_created_at", table_name="booking_status_history")
    op.drop_index("ix_booking_status_history_booking_id", table_name="booking_status_history")
    op.drop_table("booking_status_history")
