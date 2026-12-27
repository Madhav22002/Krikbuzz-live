"""add prediction cycle

Revision ID: 0002_prediction_cycle
Revises: 0001_init
Create Date: 2026-12-27
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_prediction_cycle"
down_revision: Union[str, None] = "0001_init"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("predictions", sa.Column("cycle", sa.Integer(), nullable=False, server_default="1"))
    op.drop_constraint("predictions_one_per_over", "predictions", type_="unique")
    op.create_unique_constraint(
        "predictions_one_per_over",
        "predictions",
        ["user_id", "match_id", "cycle", "innings", "over_number"],
    )
    op.alter_column("predictions", "cycle", server_default=None)


def downgrade() -> None:
    op.drop_constraint("predictions_one_per_over", "predictions", type_="unique")
    op.create_unique_constraint(
        "predictions_one_per_over",
        "predictions",
        ["user_id", "match_id", "innings", "over_number"],
    )
    op.drop_column("predictions", "cycle")
