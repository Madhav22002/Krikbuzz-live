"""add innings summaries

Revision ID: 0007_innings_summary
Revises: 0006_user_moderation
Create Date: 2026-12-27
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0007_innings_summary"
down_revision: Union[str, None] = "0006_user_moderation"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "innings_summaries",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("match_id", sa.String(length=64), nullable=False),
        sa.Column("cycle", sa.Integer(), nullable=False),
        sa.Column("innings", sa.SmallInteger(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("highlight_one", sa.Text(), nullable=False),
        sa.Column("highlight_two", sa.Text(), nullable=False),
        sa.Column("highlight_three", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["match_id"], ["matches.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("match_id", "cycle", "innings", name="innings_summaries_match_cycle_innings"),
    )


def downgrade() -> None:
    op.drop_table("innings_summaries")
