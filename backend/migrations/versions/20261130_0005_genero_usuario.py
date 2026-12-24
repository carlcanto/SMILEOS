"""Guarda el género del personal para mostrar el tratamiento profesional correcto.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("gender", sa.String(length=10), nullable=True))
    op.create_check_constraint(
        "gender_valid_values",
        "users",
        "gender IS NULL OR gender IN ('masculino', 'femenino')",
    )


def downgrade() -> None:
    op.drop_constraint("gender_valid_values", "users", type_="check")
    op.drop_column("users", "gender")
