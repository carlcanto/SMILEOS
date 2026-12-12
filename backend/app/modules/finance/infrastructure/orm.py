from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.db import Base

UNIQUE_IDEMPOTENCY_KEY = "uq_payments_idempotency_key"


class CashClosureRecord(Base):
    __tablename__ = "cash_closures"
    __table_args__ = (
        CheckConstraint("payments_count >= 0 AND voided_count >= 0", name="counts_valid"),
        CheckConstraint("counted_cash IS NULL OR counted_cash >= 0", name="counted_not_negative"),
        Index("ix_cash_closures_closed_at", "closed_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    closed_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    closed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    period_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payments_count: Mapped[int] = mapped_column(Integer)
    voided_count: Mapped[int] = mapped_column(Integer)
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    by_method: Mapped[dict[str, Any]] = mapped_column(JSONB)
    expected_cash: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    counted_cash: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    difference: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    notes: Mapped[str | None] = mapped_column(Text)


class PaymentRecord(Base):
    """Cobro. Nunca se borra ni se edita: solo se anula (``voided_*``)."""

    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name=UNIQUE_IDEMPOTENCY_KEY),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint(
            "method IN ('efectivo', 'tarjeta_credito', 'tarjeta_debito', 'transferencia', "
            "'yappy', 'cheque', 'otro')",
            name="method_valid",
        ),
        CheckConstraint(
            "(voided_at IS NULL AND voided_by IS NULL AND void_reason IS NULL) "
            "OR (voided_at IS NOT NULL AND voided_by IS NOT NULL AND void_reason IS NOT NULL)",
            name="void_complete",
        ),
        Index("ix_payments_patient_received", "patient_id", "received_at"),
        Index("ix_payments_received_at", "received_at"),
        Index(
            "ix_payments_open",
            "received_at",
            postgresql_where="cash_closure_id IS NULL",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    # Número de comprobante: identidad de la base (una secuencia). GENERATED ALWAYS impide
    # escribirlo a mano; no se reutiliza aunque el cobro se anule.
    receipt_number: Mapped[int] = mapped_column(BigInteger, Identity(always=True), unique=True)
    idempotency_key: Mapped[str] = mapped_column(String(100))
    patient_id: Mapped[UUID] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"))
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    method: Mapped[str] = mapped_column(String(20))
    concept: Mapped[str] = mapped_column(String(300))
    reference: Mapped[str | None] = mapped_column(String(120))
    notes: Mapped[str | None] = mapped_column(Text)
    appointment_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("appointments.id", ondelete="RESTRICT")
    )
    plan_item_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("treatment_plan_items.id", ondelete="RESTRICT")
    )
    received_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    cash_closure_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("cash_closures.id", ondelete="RESTRICT"), index=True
    )
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    voided_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    void_reason: Mapped[str | None] = mapped_column(Text)
