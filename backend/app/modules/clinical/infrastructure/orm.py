from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.db import Base

UNIQUE_PROCEDURE_CODE = "uq_procedure_catalog_code"
UNIQUE_EVOLUTION_APPOINTMENT = "uq_evolutions_appointment_id"
FK_EVOLUTION_PLAN_ITEM = "fk_evolutions_plan_item_id_treatment_plan_items"
FK_PAYMENT_PLAN_ITEM = "fk_payments_plan_item_id_treatment_plan_items"


class ProcedureRecord(Base):
    __tablename__ = "procedure_catalog"
    __table_args__ = (
        CheckConstraint("default_price IS NULL OR default_price >= 0", name="price_not_negative"),
        # "d1110" y "D1110" son el mismo procedimiento.
        Index(UNIQUE_PROCEDURE_CODE, text("lower(code)"), unique=True),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str | None] = mapped_column(String(60))
    default_price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    active: Mapped[bool] = mapped_column(server_default=text("true"), default=True)


class TreatmentPlanRecord(Base):
    __tablename__ = "treatment_plans"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    patient_id: Mapped[UUID] = mapped_column(
        ForeignKey("patients.id", ondelete="RESTRICT"), index=True
    )
    title: Mapped[str] = mapped_column(String(120))
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), onupdate=text("now()")
    )


class PlanItemRecord(Base):
    __tablename__ = "treatment_plan_items"
    __table_args__ = (
        CheckConstraint(
            "status IN ('propuesto', 'aprobado', 'en_proceso', 'completado')", name="status_valid"
        ),
        CheckConstraint("estimated_cost >= 0", name="cost_not_negative"),
        CheckConstraint(
            "end_date IS NULL OR start_date IS NULL OR end_date >= start_date",
            name="dates_ordered",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    plan_id: Mapped[UUID] = mapped_column(
        ForeignKey("treatment_plans.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int]
    phase: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text)
    teeth: Mapped[list[int]] = mapped_column(
        ARRAY(SmallInteger), server_default=text("'{}'"), default=list
    )
    procedure_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("procedure_catalog.id", ondelete="RESTRICT")
    )
    procedures: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16))
    estimated_cost: Mapped[Decimal] = mapped_column(Numeric(10, 2), server_default=text("0"))
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)


class EvolutionRecord(Base):
    """Nota clínica firmada: de solo inserción (un disparador impide UPDATE y DELETE)."""

    __tablename__ = "evolutions"
    __table_args__ = (
        UniqueConstraint("appointment_id", name=UNIQUE_EVOLUTION_APPOINTMENT),
        Index("ix_evolutions_patient_signed", "patient_id", "signed_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    patient_id: Mapped[UUID] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"))
    appointment_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("appointments.id", ondelete="RESTRICT")
    )
    plan_item_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("treatment_plan_items.id", ondelete="RESTRICT")
    )
    author_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    findings: Mapped[str] = mapped_column(Text)
    procedure: Mapped[str] = mapped_column(Text)
    instructions: Mapped[str] = mapped_column(Text)
    signature_name: Mapped[str] = mapped_column(String(120))
    signed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AddendumRecord(Base):
    """Adenda de una evolución: también de solo inserción."""

    __tablename__ = "evolution_addenda"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    evolution_id: Mapped[UUID] = mapped_column(
        ForeignKey("evolutions.id", ondelete="RESTRICT"), index=True
    )
    text: Mapped[str] = mapped_column(Text)
    author_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ClinicalDocumentRecord(Base):
    __tablename__ = "clinical_documents"
    __table_args__ = (
        CheckConstraint(
            "document_type IN ('receta', 'referencia', 'incapacidad', 'consentimiento', "
            "'constancia')",
            name="type_valid",
        ),
        CheckConstraint(
            "(voided_at IS NULL) = (void_reason IS NULL)", name="void_reason_with_date"
        ),
        Index("ix_clinical_documents_patient_issued", "patient_id", "issued_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    patient_id: Mapped[UUID] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"))
    appointment_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("appointments.id", ondelete="SET NULL")
    )
    document_type: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(120))
    content: Mapped[str] = mapped_column(Text)
    issued_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    void_reason: Mapped[str | None] = mapped_column(String(500))


class ChartRecord(Base):
    """Versiones del odontograma y del periodontograma (jsonb validado por la API)."""

    __tablename__ = "dental_charts"
    __table_args__ = (
        CheckConstraint("kind IN ('odontogram', 'periodontogram')", name="kind_valid"),
        Index("ix_dental_charts_patient_kind_recorded", "patient_id", "kind", "recorded_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    kind: Mapped[str] = mapped_column(String(16))
    patient_id: Mapped[UUID] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"))
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)
    notes: Mapped[str | None] = mapped_column(Text)
    recorded_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
