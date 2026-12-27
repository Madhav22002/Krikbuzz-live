"""initial schema

Revision ID: 0001_init
Revises:
Create Date: 2026-12-26
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_init"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("role IN ('FAN', 'ADMIN')", name="users_role_check"),
        sa.UniqueConstraint("email", name="users_email_key"),
    )

    op.create_table(
        "matches",
        sa.Column("id", sa.String(length=64), primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("format", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("cycle", sa.Integer(), nullable=False),
        sa.Column("team_a", sa.String(length=64), nullable=False),
        sa.Column("team_b", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "balls",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True, nullable=False),
        sa.Column("match_id", sa.String(length=64), sa.ForeignKey("matches.id"), nullable=False),
        sa.Column("seq", sa.BigInteger(), nullable=False),
        sa.Column("cycle", sa.Integer(), nullable=False),
        sa.Column("innings", sa.SmallInteger(), nullable=False),
        sa.Column("over_number", sa.SmallInteger(), nullable=False),
        sa.Column("ball_in_over", sa.SmallInteger(), nullable=False),
        sa.Column("batter", sa.String(length=128), nullable=True),
        sa.Column("bowler", sa.String(length=128), nullable=True),
        sa.Column("runs_off_bat", sa.SmallInteger(), nullable=False),
        sa.Column("extras", sa.SmallInteger(), nullable=False),
        sa.Column("extra_type", sa.String(length=16), nullable=False),
        sa.Column("is_legal", sa.Boolean(), nullable=False),
        sa.Column("wicket", sa.Boolean(), nullable=False),
        sa.Column("wicket_type", sa.String(length=32), nullable=True),
        sa.Column("commentary", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("match_id", "seq", name="balls_match_seq_unique"),
    )
    op.create_index("ix_balls_match_seq", "balls", ["match_id", "seq"])

    op.create_table(
        "predictions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("match_id", sa.String(length=64), sa.ForeignKey("matches.id"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("innings", sa.SmallInteger(), nullable=False),
        sa.Column("over_number", sa.SmallInteger(), nullable=False),
        sa.Column("bucket", sa.String(length=8), nullable=False),
        sa.Column("points", sa.SmallInteger(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("bucket IN ('0-5', '6-10', '11+')", name="predictions_bucket_check"),
        sa.UniqueConstraint("user_id", "match_id", "innings", "over_number", name="predictions_one_per_over"),
    )
    op.create_index("ix_predictions_match_over", "predictions", ["match_id", "innings", "over_number"])

    op.create_table(
        "chat_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("match_id", sa.String(length=64), sa.ForeignKey("matches.id"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_chat_messages_match_created", "chat_messages", ["match_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_chat_messages_match_created", table_name="chat_messages")
    op.drop_table("chat_messages")
    op.drop_index("ix_predictions_match_over", table_name="predictions")
    op.drop_table("predictions")
    op.drop_index("ix_balls_match_seq", table_name="balls")
    op.drop_table("balls")
    op.drop_table("matches")
    op.drop_table("users")
