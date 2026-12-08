"""add admin action audit logs

Revision ID: e4f9a2b7c6d1
Revises: d8c3a1f6b5e2
Create Date: 2026-06-13 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e4f9a2b7c6d1"
down_revision: Union[str, None] = "d8c3a1f6b5e2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "admin_action_audit_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("admin_telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("booking_id", sa.Integer(), nullable=True),
        sa.Column("target_type", sa.String(length=60), nullable=True),
        sa.Column("target_id", sa.String(length=80), nullable=True),
        sa.Column("old_values", sa.Text(), nullable=True),
        sa.Column("new_values", sa.Text(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["booking_id"], ["bookings.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_admin_action_audit_logs_admin", "admin_action_audit_logs", ["admin_telegram_id"])
    op.create_index("ix_admin_action_audit_logs_action", "admin_action_audit_logs", ["action"])
    op.create_index("ix_admin_action_audit_logs_booking", "admin_action_audit_logs", ["booking_id"])
    op.create_index("ix_admin_action_audit_logs_created_at", "admin_action_audit_logs", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_admin_action_audit_logs_created_at", table_name="admin_action_audit_logs")
    op.drop_index("ix_admin_action_audit_logs_booking", table_name="admin_action_audit_logs")
    op.drop_index("ix_admin_action_audit_logs_action", table_name="admin_action_audit_logs")
    op.drop_index("ix_admin_action_audit_logs_admin", table_name="admin_action_audit_logs")
    op.drop_table("admin_action_audit_logs")
