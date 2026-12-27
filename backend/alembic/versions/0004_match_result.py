"""add match result fields

Revision ID: 0004_match_result
Revises: 0003_push_and_settings
Create Date: 2026-12-27
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004_match_result"
down_revision: Union[str, None] = "0003_push_and_settings"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("matches", sa.Column("result", sa.String(length=255), nullable=True))
    op.add_column("matches", sa.Column("winner", sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column("matches", "winner")
    op.drop_column("matches", "result")
