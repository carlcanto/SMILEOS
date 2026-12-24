"""Pacientes: ficha, antecedentes médicos y odontológicos, y consentimientos.

La cédula es única entre fichas vigentes (índice parcial): una ficha con borrado lógico no
la bloquea. La búsqueda usa un índice de trigramas (``pg_trgm``, disponible en Postgres y en
Supabase) sobre un texto normalizado sin tildes.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("patients", "patient_medical_histories", "patient_consents")


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.create_table(
        "patients",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("record_number", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("cedula", sa.String(length=32), nullable=False),
        sa.Column("first_name", sa.String(length=80), nullable=False),
        sa.Column("last_name", sa.String(length=80), nullable=False),
        sa.Column("birth_date", sa.Date(), nullable=False),
        sa.Column("sex", sa.String(length=16), nullable=True),
        sa.Column("nationality", sa.String(length=60), nullable=True),
        sa.Column("marital_status", sa.String(length=16), nullable=True),
        sa.Column("occupation", sa.String(length=80), nullable=True),
        sa.Column("phone", sa.String(length=32), nullable=True),
        sa.Column("phone_secondary", sa.String(length=32), nullable=True),
        sa.Column("email", sa.String(length=254), nullable=True),
        sa.Column("province", sa.String(length=60), nullable=True),
        sa.Column("district", sa.String(length=80), nullable=True),
        sa.Column("township", sa.String(length=80), nullable=True),
        sa.Column("address", sa.String(length=300), nullable=True),
        sa.Column("emergency_name", sa.String(length=120), nullable=True),
        sa.Column("emergency_relationship", sa.String(length=60), nullable=True),
        sa.Column("emergency_phone", sa.String(length=32), nullable=True),
        sa.Column("emergency_phone_alt", sa.String(length=32), nullable=True),
        sa.Column(
            "status", sa.String(length=16), server_default=sa.text("'activo'"), nullable=False
        ),
        sa.Column(
            "patient_type", sa.String(length=16), server_default=sa.text("'nuevo'"), nullable=False
        ),
        sa.Column("admin_notes", sa.Text(), nullable=True),
        sa.Column("search_text", sa.Text(), nullable=False),
        sa.Column("registered_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "sex IS NULL OR sex IN ('femenino', 'masculino', 'otro', 'no_indica')",
            name=op.f("ck_patients_sex_valid_values"),
        ),
        sa.CheckConstraint(
            "marital_status IS NULL OR marital_status IN "
            "('soltero', 'casado', 'union_libre', 'divorciado', 'viudo', 'otro')",
            name=op.f("ck_patients_marital_status_valid_values"),
        ),
        sa.CheckConstraint(
            "status IN ('activo', 'inactivo')", name=op.f("ck_patients_status_valid_values")
        ),
        sa.CheckConstraint(
            "patient_type IN ('nuevo', 'recurrente')", name=op.f("ck_patients_type_valid_values")
        ),
        sa.CheckConstraint("length(trim(cedula)) > 0", name=op.f("ck_patients_cedula_not_blank")),
        sa.ForeignKeyConstraint(
            ["registered_by"], ["users.id"], name=op.f("fk_patients_registered_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["deleted_by"], ["users.id"], name=op.f("fk_patients_deleted_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_patients")),
        sa.UniqueConstraint("record_number", name=op.f("uq_patients_record_number")),
    )
    op.create_index(
        "uq_patients_cedula_vigente",
        "patients",
        ["cedula"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "ix_patients_search_text_trgm",
        "patients",
        ["search_text"],
        postgresql_using="gin",
        postgresql_ops={"search_text": "gin_trgm_ops"},
    )
    op.create_index(op.f("ix_patients_deleted_at"), "patients", ["deleted_at"])

    op.create_table(
        "patient_medical_histories",
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column(
            "conditions",
            postgresql.ARRAY(sa.String(length=32)),
            server_default=sa.text("'{}'::varchar[]"),
            nullable=False,
        ),
        sa.Column("has_disease", sa.Boolean(), nullable=True),
        sa.Column("has_allergies", sa.Boolean(), nullable=True),
        sa.Column("allergy_description", sa.Text(), nullable=True),
        sa.Column("takes_medication", sa.Boolean(), nullable=True),
        sa.Column("medications", sa.Text(), nullable=True),
        sa.Column("had_surgery", sa.Boolean(), nullable=True),
        sa.Column("surgeries", sa.Text(), nullable=True),
        sa.Column("had_hospitalization", sa.Boolean(), nullable=True),
        sa.Column("hospitalizations", sa.Text(), nullable=True),
        sa.Column("has_other_condition", sa.Boolean(), nullable=True),
        sa.Column("medical_notes", sa.Text(), nullable=True),
        sa.Column("had_dental_treatment", sa.Boolean(), nullable=True),
        sa.Column("dental_treatments", sa.Text(), nullable=True),
        sa.Column("last_dental_visit", sa.String(length=60), nullable=True),
        sa.Column("had_extractions", sa.Boolean(), nullable=True),
        sa.Column("used_orthodontics", sa.Boolean(), nullable=True),
        sa.Column("has_dental_pain", sa.Boolean(), nullable=True),
        sa.Column("has_sensitivity", sa.Boolean(), nullable=True),
        sa.Column("has_gum_bleeding", sa.Boolean(), nullable=True),
        sa.Column("has_oral_problem", sa.Boolean(), nullable=True),
        sa.Column("oral_problems", sa.Text(), nullable=True),
        sa.Column("dental_notes", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patients.id"],
            name=op.f("fk_patient_medical_histories_patient_id_patients"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_patient_medical_histories_updated_by_users"),
        ),
        sa.PrimaryKeyConstraint("patient_id", name=op.f("pk_patient_medical_histories")),
    )

    op.create_table(
        "patient_consents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("consent_type", sa.String(length=16), nullable=False),
        sa.Column("accepted", sa.Boolean(), nullable=False),
        sa.Column("accepted_on", sa.Date(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("recorded_by", sa.Uuid(), nullable=True),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "consent_type IN ('datos', 'odontologico', 'tutor')",
            name=op.f("ck_patient_consents_type_valid_values"),
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patients.id"],
            name=op.f("fk_patient_consents_patient_id_patients"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by"], ["users.id"], name=op.f("fk_patient_consents_recorded_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_patient_consents")),
    )
    op.create_index(op.f("ix_patient_consents_patient_id"), "patient_consents", ["patient_id"])
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("patient_consents")
    op.drop_table("patient_medical_histories")
    op.drop_index("ix_patients_search_text_trgm", table_name="patients")
    op.drop_index("uq_patients_cedula_vigente", table_name="patients")
    op.drop_table("patients")
