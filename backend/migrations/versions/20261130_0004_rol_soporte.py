"""Agrega el rol de soporte al catálogo de identidad.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-30
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute(
        "INSERT INTO roles (code, description) VALUES "
        "('soporte', 'Brinda soporte técnico al sistema.') "
        "ON CONFLICT (code) DO NOTHING"
    )


def downgrade() -> None:
    # Sin el rol, sus asignaciones no pueden quedar: la llave foránea impediría bajar.
    op.execute("DELETE FROM user_roles WHERE role_code = 'soporte'")
    op.execute("DELETE FROM roles WHERE code = 'soporte'")
