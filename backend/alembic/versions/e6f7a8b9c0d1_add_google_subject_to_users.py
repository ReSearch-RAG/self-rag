"""add Google subject to users

Revision ID: e6f7a8b9c0d1
revises: d4e5f6a7b8c9
Create Date: 2026-11-26 15:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e6f7a8b9c0d1"
down_revision: Union[str, Sequence[str], None] = "d4e5f6a7b8c9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("users", "hashed_password", existing_type=sa.String(), nullable=True)
    op.add_column(
        "users",
        sa.Column("google_subject", sa.String(), nullable=True),
    )
    op.create_index(
        op.f("ix_users_google_subject"),
        "users",
        ["google_subject"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_users_google_subject"), table_name="users")
    op.drop_column("users", "google_subject")
    op.execute(
        "UPDATE users SET hashed_password = "
        "'$2b$12$placeholder000000000000000000000000000000000000000' "
        "WHERE hashed_password IS NULL"
    )
    op.alter_column("users", "hashed_password", existing_type=sa.String(), nullable=False)
