"""Expediente clínico: catálogo de procedimientos, planes de tratamiento, evoluciones con
adendas, documentos clínicos y versiones del odontograma y del periodontograma.

Las evoluciones firmadas y sus adendas son de solo inserción: un disparador rechaza
cualquier UPDATE o DELETE, como en ``audit_log``. TRUNCATE no se bloquea (es
administración de la base, no de la app).

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = (
    "procedure_catalog",
    "treatment_plans",
    "treatment_plan_items",
    "evolutions",
    "evolution_addenda",
    "clinical_documents",
    "dental_charts",
)
IMMUTABLE = ("evolutions", "evolution_addenda")


def upgrade() -> None:
    op.create_table(
        "procedure_catalog",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("category", sa.String(length=60), nullable=True),
        sa.Column("default_price", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.CheckConstraint(
            "default_price IS NULL OR default_price >= 0",
            name=op.f("ck_procedure_catalog_price_not_negative"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_procedure_catalog")),
        sa.UniqueConstraint("code", name=op.f("uq_procedure_catalog_code")),
    )
    op.create_table(
        "dental_charts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('odontogram', 'periodontogram')", name=op.f("ck_dental_charts_kind_valid")
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patients.id"],
            name=op.f("fk_dental_charts_patient_id_patients"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by"],
            ["users.id"],
            name=op.f("fk_dental_charts_recorded_by_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dental_charts")),
    )
    op.create_index(
        "ix_dental_charts_patient_kind_recorded",
        "dental_charts",
        ["patient_id", "kind", "recorded_at"],
        unique=False,
    )
    op.create_table(
        "treatment_plans",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_treatment_plans_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patients.id"],
            name=op.f("fk_treatment_plans_patient_id_patients"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_treatment_plans")),
    )
    op.create_index(
        op.f("ix_treatment_plans_patient_id"), "treatment_plans", ["patient_id"], unique=False
    )
    op.create_table(
        "clinical_documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("appointment_id", sa.Uuid(), nullable=True),
        sa.Column("document_type", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("issued_by", sa.Uuid(), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("void_reason", sa.String(length=500), nullable=True),
        sa.CheckConstraint(
            "document_type IN ('receta', 'referencia', 'incapacidad', 'consentimiento', "
            "'constancia')",
            name=op.f("ck_clinical_documents_type_valid"),
        ),
        sa.CheckConstraint(
            "(voided_at IS NULL) = (void_reason IS NULL)",
            name=op.f("ck_clinical_documents_void_reason_with_date"),
        ),
        sa.ForeignKeyConstraint(
            ["appointment_id"],
            ["appointments.id"],
            name=op.f("fk_clinical_documents_appointment_id_appointments"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["issued_by"],
            ["users.id"],
            name=op.f("fk_clinical_documents_issued_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patients.id"],
            name=op.f("fk_clinical_documents_patient_id_patients"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_clinical_documents")),
    )
    op.create_index(
        "ix_clinical_documents_patient_issued",
        "clinical_documents",
        ["patient_id", "issued_at"],
        unique=False,
    )
    op.create_table(
        "treatment_plan_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("plan_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("phase", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "teeth",
            postgresql.ARRAY(sa.SmallInteger()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("procedure_id", sa.Uuid(), nullable=True),
        sa.Column("procedures", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column(
            "estimated_cost",
            sa.Numeric(precision=10, scale=2),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "status IN ('propuesto', 'aprobado', 'en_proceso', 'completado')",
            name=op.f("ck_treatment_plan_items_status_valid"),
        ),
        sa.CheckConstraint(
            "end_date IS NULL OR start_date IS NULL OR end_date >= start_date",
            name=op.f("ck_treatment_plan_items_dates_ordered"),
        ),
        sa.CheckConstraint(
            "estimated_cost >= 0", name=op.f("ck_treatment_plan_items_cost_not_negative")
        ),
        sa.ForeignKeyConstraint(
            ["plan_id"],
            ["treatment_plans.id"],
            name=op.f("fk_treatment_plan_items_plan_id_treatment_plans"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["procedure_id"],
            ["procedure_catalog.id"],
            name=op.f("fk_treatment_plan_items_procedure_id_procedure_catalog"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_treatment_plan_items")),
    )
    op.create_index(
        op.f("ix_treatment_plan_items_plan_id"), "treatment_plan_items", ["plan_id"], unique=False
    )
    op.create_table(
        "evolutions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("appointment_id", sa.Uuid(), nullable=True),
        sa.Column("plan_item_id", sa.Uuid(), nullable=True),
        sa.Column("author_id", sa.Uuid(), nullable=False),
        sa.Column("findings", sa.Text(), nullable=False),
        sa.Column("procedure", sa.Text(), nullable=False),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column("signature_name", sa.String(length=120), nullable=False),
        sa.Column("signed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["appointment_id"],
            ["appointments.id"],
            name=op.f("fk_evolutions_appointment_id_appointments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["author_id"],
            ["users.id"],
            name=op.f("fk_evolutions_author_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patients.id"],
            name=op.f("fk_evolutions_patient_id_patients"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["plan_item_id"],
            ["treatment_plan_items.id"],
            name=op.f("fk_evolutions_plan_item_id_treatment_plan_items"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evolutions")),
        sa.UniqueConstraint("appointment_id", name="uq_evolutions_appointment_id"),
    )
    op.create_index(
        "ix_evolutions_patient_signed", "evolutions", ["patient_id", "signed_at"], unique=False
    )
    op.create_table(
        "evolution_addenda",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("evolution_id", sa.Uuid(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["author_id"],
            ["users.id"],
            name=op.f("fk_evolution_addenda_author_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["evolution_id"],
            ["evolutions.id"],
            name=op.f("fk_evolution_addenda_evolution_id_evolutions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evolution_addenda")),
    )
    op.create_index(
        op.f("ix_evolution_addenda_evolution_id"),
        "evolution_addenda",
        ["evolution_id"],
        unique=False,
    )
    op.execute(
        """
        CREATE FUNCTION clinical_note_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'la nota clinica firmada es de solo insercion';
        END;
        $$
        """
    )
    for table in IMMUTABLE:
        op.execute(
            f"CREATE TRIGGER trg_{table}_immutable BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION clinical_note_immutable()"
        )
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    for table in IMMUTABLE:
        op.execute(f"DROP TRIGGER trg_{table}_immutable ON {table}")
    op.execute("DROP FUNCTION clinical_note_immutable()")
    op.drop_index(op.f("ix_evolution_addenda_evolution_id"), table_name="evolution_addenda")
    op.drop_table("evolution_addenda")
    op.drop_index("ix_evolutions_patient_signed", table_name="evolutions")
    op.drop_table("evolutions")
    op.drop_index(op.f("ix_treatment_plan_items_plan_id"), table_name="treatment_plan_items")
    op.drop_table("treatment_plan_items")
    op.drop_index("ix_clinical_documents_patient_issued", table_name="clinical_documents")
    op.drop_table("clinical_documents")
    op.drop_index(op.f("ix_treatment_plans_patient_id"), table_name="treatment_plans")
    op.drop_table("treatment_plans")
    op.drop_index("ix_dental_charts_patient_kind_recorded", table_name="dental_charts")
    op.drop_table("dental_charts")
    op.drop_table("procedure_catalog")
