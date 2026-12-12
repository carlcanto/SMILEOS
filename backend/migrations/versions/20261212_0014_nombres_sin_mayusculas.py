"""Consultorios y códigos de procedimiento únicos sin distinguir mayúsculas.

Si ya hubiera dos que solo difieren en mayúsculas, la migración falla y hay que renombrar
uno antes de volver a correrla.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-12 10:20:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("uq_rooms_name", "rooms", type_="unique")
    op.create_index("uq_rooms_name", "rooms", [sa.text("lower(name)")], unique=True)
    op.drop_constraint("uq_procedure_catalog_code", "procedure_catalog", type_="unique")
    op.create_index(
        "uq_procedure_catalog_code", "procedure_catalog", [sa.text("lower(code)")], unique=True
    )


def downgrade() -> None:
    op.drop_index("uq_procedure_catalog_code", table_name="procedure_catalog")
    op.create_unique_constraint("uq_procedure_catalog_code", "procedure_catalog", ["code"])
    op.drop_index("uq_rooms_name", table_name="rooms")
    op.create_unique_constraint("uq_rooms_name", "rooms", ["name"])
