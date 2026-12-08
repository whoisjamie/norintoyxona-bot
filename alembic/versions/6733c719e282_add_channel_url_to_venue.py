"""add channel_url to venue

Revision ID: 6733c719e282
Revises: 5622b608d171
Create Date: 2026-02-13 18:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6733c719e282'
down_revision: Union[str, None] = '5622b608d171'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('venues', sa.Column('channel_url', sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column('venues', 'channel_url')
