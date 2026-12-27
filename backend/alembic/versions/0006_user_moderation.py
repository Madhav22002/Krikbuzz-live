"""add fan ban and timeout fields

Revision ID: 0006_user_moderation
Revises: 0005_match_stage
Create Date: 2026-12-27
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0006_user_moderation"
down_revision: Union[str, None] = "0005_match_stage"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("banned", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("users", sa.Column("timeout_until", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "timeout_until")
    op.drop_column("users", "banned")
