from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.db import Base


class PatientRecord(Base):
    __tablename__ = "patients"
    __table_args__ = (
        # Una cédula no se repite entre fichas vigentes; una ficha borrada no la bloquea.
        Index(
            "uq_patients_cedula_vigente",
            "cedula",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_patients_search_text_trgm",
            "search_text",
            postgresql_using="gin",
            postgresql_ops={"search_text": "gin_trgm_ops"},
        ),
        CheckConstraint(
            "sex IS NULL OR sex IN ('femenino', 'masculino', 'otro', 'no_indica')",
            name="sex_valid_values",
        ),
        CheckConstraint(
            "marital_status IS NULL OR marital_status IN "
            "('soltero', 'casado', 'union_libre', 'divorciado', 'viudo', 'otro')",
            name="marital_status_valid_values",
        ),
        CheckConstraint("status IN ('activo', 'inactivo')", name="status_valid_values"),
        CheckConstraint("patient_type IN ('nuevo', 'recurrente')", name="type_valid_values"),
        CheckConstraint("length(trim(cedula)) > 0", name="cedula_not_blank"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    # Número de expediente correlativo; lo asigna la base (sin COUNT()+1).
    record_number: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    cedula: Mapped[str] = mapped_column(String(32))
    first_name: Mapped[str] = mapped_column(String(80))
    last_name: Mapped[str] = mapped_column(String(80))
    birth_date: Mapped[date] = mapped_column(Date)
    sex: Mapped[str | None] = mapped_column(String(16))
    nationality: Mapped[str | None] = mapped_column(String(60))
    marital_status: Mapped[str | None] = mapped_column(String(16))
    occupation: Mapped[str | None] = mapped_column(String(80))
    phone: Mapped[str | None] = mapped_column(String(32))
    phone_secondary: Mapped[str | None] = mapped_column(String(32))
    email: Mapped[str | None] = mapped_column(String(254))
    province: Mapped[str | None] = mapped_column(String(60))
    district: Mapped[str | None] = mapped_column(String(80))
    township: Mapped[str | None] = mapped_column(String(80))
    address: Mapped[str | None] = mapped_column(String(300))
    emergency_name: Mapped[str | None] = mapped_column(String(120))
    emergency_relationship: Mapped[str | None] = mapped_column(String(60))
    emergency_phone: Mapped[str | None] = mapped_column(String(32))
    emergency_phone_alt: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), server_default=text("'activo'"))
    patient_type: Mapped[str] = mapped_column(String(16), server_default=text("'nuevo'"))
    admin_notes: Mapped[str | None] = mapped_column(Text)
    # Cédula, nombres y teléfonos en minúsculas y sin tildes: lo calcula el dominio.
    search_text: Mapped[str] = mapped_column(Text)
    registered_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    deleted_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))


class MedicalHistoryRecord(Base):
    __tablename__ = "patient_medical_histories"

    patient_id: Mapped[UUID] = mapped_column(
        ForeignKey("patients.id", ondelete="CASCADE"), primary_key=True
    )
    conditions: Mapped[list[str]] = mapped_column(
        ARRAY(String(32)), server_default=text("'{}'::varchar[]")
    )
    has_disease: Mapped[bool | None] = mapped_column(Boolean)
    has_allergies: Mapped[bool | None] = mapped_column(Boolean)
    allergy_description: Mapped[str | None] = mapped_column(Text)
    takes_medication: Mapped[bool | None] = mapped_column(Boolean)
    medications: Mapped[str | None] = mapped_column(Text)
    had_surgery: Mapped[bool | None] = mapped_column(Boolean)
    surgeries: Mapped[str | None] = mapped_column(Text)
    had_hospitalization: Mapped[bool | None] = mapped_column(Boolean)
    hospitalizations: Mapped[str | None] = mapped_column(Text)
    has_other_condition: Mapped[bool | None] = mapped_column(Boolean)
    medical_notes: Mapped[str | None] = mapped_column(Text)
    had_dental_treatment: Mapped[bool | None] = mapped_column(Boolean)
    dental_treatments: Mapped[str | None] = mapped_column(Text)
    last_dental_visit: Mapped[str | None] = mapped_column(String(60))
    had_extractions: Mapped[bool | None] = mapped_column(Boolean)
    used_orthodontics: Mapped[bool | None] = mapped_column(Boolean)
    has_dental_pain: Mapped[bool | None] = mapped_column(Boolean)
    has_sensitivity: Mapped[bool | None] = mapped_column(Boolean)
    has_gum_bleeding: Mapped[bool | None] = mapped_column(Boolean)
    has_oral_problem: Mapped[bool | None] = mapped_column(Boolean)
    oral_problems: Mapped[str | None] = mapped_column(Text)
    dental_notes: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))


class ConsentRecord(Base):
    """Registro de solo inserción: revocar un consentimiento es agregar otro registro."""

    __tablename__ = "patient_consents"
    __table_args__ = (
        CheckConstraint(
            "consent_type IN ('datos', 'odontologico', 'tutor')", name="type_valid_values"
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    patient_id: Mapped[UUID] = mapped_column(
        ForeignKey("patients.id", ondelete="CASCADE"), index=True
    )
    consent_type: Mapped[str] = mapped_column(String(16))
    accepted: Mapped[bool] = mapped_column(Boolean)
    accepted_on: Mapped[date] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)
    recorded_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
