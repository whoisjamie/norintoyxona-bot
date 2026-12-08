"""add deposit paid amount

Revision ID: a2c5d8e7f9b1
Revises: f1a7d2e9c4b8
Create Date: 2026-06-14 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a2c5d8e7f9b1"
down_revision: Union[str, None] = "f1a7d2e9c4b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("bookings", sa.Column("deposit_paid_amount", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("bookings", "deposit_paid_amount")
