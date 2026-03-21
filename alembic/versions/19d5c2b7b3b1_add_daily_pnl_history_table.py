"""Add daily pnl history table

Revision ID: 19d5c2b7b3b1
Revises: 897698fb9550
Create Date: 2026-03-21 00:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "19d5c2b7b3b1"
down_revision: Union[str, None] = "897698fb9550"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "dailypnlhistory",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("pnl", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("day", name="uq_dailypnlhistory_day"),
    )
    op.create_index(op.f("ix_dailypnlhistory_day"), "dailypnlhistory", ["day"], unique=False)
    op.create_index(op.f("ix_dailypnlhistory_id"), "dailypnlhistory", ["id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_dailypnlhistory_id"), table_name="dailypnlhistory")
    op.drop_index(op.f("ix_dailypnlhistory_day"), table_name="dailypnlhistory")
    op.drop_table("dailypnlhistory")
