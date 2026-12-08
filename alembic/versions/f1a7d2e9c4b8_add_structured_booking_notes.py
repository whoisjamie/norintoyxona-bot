"""add structured booking notes

Revision ID: f1a7d2e9c4b8
Revises: e4f9a2b7c6d1
Create Date: 2026-06-13 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f1a7d2e9c4b8"
down_revision: Union[str, None] = "e4f9a2b7c6d1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "booking_notes",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("booking_id", sa.Integer(), nullable=False),
        sa.Column("author_admin_telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("visible_to_client", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("sent_to_client_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["booking_id"], ["bookings.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_booking_notes_booking_id", "booking_notes", ["booking_id"])
    op.create_index("ix_booking_notes_visible_to_client", "booking_notes", ["visible_to_client"])
    op.create_index("ix_booking_notes_deleted_at", "booking_notes", ["deleted_at"])

    op.execute(
        """
        INSERT INTO booking_notes
            (booking_id, author_admin_telegram_id, text, visible_to_client, sent_to_client_at, created_at)
        SELECT
            id,
            0,
            admin_notes,
            false,
            NULL,
            COALESCE(created_at, now())
        FROM bookings
        WHERE admin_notes IS NOT NULL AND length(trim(admin_notes)) > 0
        """
    )
    op.execute(
        """
        INSERT INTO booking_notes
            (booking_id, author_admin_telegram_id, text, visible_to_client, sent_to_client_at, created_at)
        SELECT
            id,
            0,
            client_visible_notes,
            true,
            COALESCE(created_at, now()),
            COALESCE(created_at, now())
        FROM bookings
        WHERE client_visible_notes IS NOT NULL AND length(trim(client_visible_notes)) > 0
        """
    )


def downgrade() -> None:
    op.drop_index("ix_booking_notes_deleted_at", table_name="booking_notes")
    op.drop_index("ix_booking_notes_visible_to_client", table_name="booking_notes")
    op.drop_index("ix_booking_notes_booking_id", table_name="booking_notes")
    op.drop_table("booking_notes")
