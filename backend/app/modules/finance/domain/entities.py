"""Cobros, comprobantes y cierres de caja.

El comprobante es un recibo interno numerado, no una factura fiscal [POR CONFIRMAR, D-30].
Un cobro nunca se borra ni se edita: se anula con motivo y su número queda usado.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

ZERO = Decimal("0.00")


class PaymentMethod(StrEnum):
    """Formas de pago [POR CONFIRMAR, D-31]."""

    EFECTIVO = "efectivo"
    TARJETA_CREDITO = "tarjeta_credito"
    TARJETA_DEBITO = "tarjeta_debito"
    TRANSFERENCIA = "transferencia"
    YAPPY = "yappy"
    CHEQUE = "cheque"
    OTRO = "otro"


def receipt_code(number: int) -> str:
    """Número visible del comprobante: ``R-000123``."""
    return f"R-{number:06d}"


@dataclass
class Payment:
    id: UUID
    patient_id: UUID
    amount: Decimal
    method: PaymentMethod
    concept: str
    idempotency_key: str
    received_by: UUID
    received_at: datetime
    receipt_number: int = 0
    reference: str | None = None
    notes: str | None = None
    appointment_id: UUID | None = None
    plan_item_id: UUID | None = None
    cash_closure_id: UUID | None = None
    voided_at: datetime | None = None
    voided_by: UUID | None = None
    void_reason: str | None = None

    @property
    def receipt_code(self) -> str:
        return receipt_code(self.receipt_number)

    @property
    def voided(self) -> bool:
        return self.voided_at is not None

    def same_request(self, other: "Payment") -> bool:
        """¿Es la misma petición? Se usa al repetir una clave de idempotencia."""
        return (
            self.patient_id == other.patient_id
            and self.amount == other.amount
            and self.method == other.method
            and self.concept == other.concept
            and self.reference == other.reference
            and self.appointment_id == other.appointment_id
            and self.plan_item_id == other.plan_item_id
        )


@dataclass(frozen=True)
class Totals:
    """Resumen de un conjunto de cobros. Los anulados se cuentan aparte y no suman."""

    payments_count: int
    voided_count: int
    total: Decimal
    by_method: dict[str, Decimal]
    expected_cash: Decimal
    period_start: datetime | None
    period_end: datetime | None


def summarize(payments: Iterable[Payment]) -> Totals:
    by_method: dict[str, Decimal] = {}
    count = voided = 0
    total = ZERO
    times: list[datetime] = []
    for payment in payments:
        times.append(payment.received_at)
        if payment.voided:
            voided += 1
            continue
        count += 1
        total += payment.amount
        by_method[payment.method.value] = by_method.get(payment.method.value, ZERO) + (
            payment.amount
        )
    return Totals(
        payments_count=count,
        voided_count=voided,
        total=total,
        by_method=dict(sorted(by_method.items())),
        expected_cash=by_method.get(PaymentMethod.EFECTIVO.value, ZERO),
        period_start=min(times) if times else None,
        period_end=max(times) if times else None,
    )


@dataclass
class CashClosure:
    id: UUID
    closed_by: UUID
    closed_at: datetime
    payments_count: int = 0
    voided_count: int = 0
    total: Decimal = ZERO
    by_method: dict[str, Decimal] = field(default_factory=dict)
    expected_cash: Decimal = ZERO
    counted_cash: Decimal | None = None
    difference: Decimal | None = None
    period_start: datetime | None = None
    period_end: datetime | None = None
    notes: str | None = None

    def apply(self, totals: Totals) -> None:
        self.payments_count = totals.payments_count
        self.voided_count = totals.voided_count
        self.total = totals.total
        self.by_method = totals.by_method
        self.expected_cash = totals.expected_cash
        self.period_start = totals.period_start
        self.period_end = totals.period_end
        if self.counted_cash is not None:
            self.difference = self.counted_cash - self.expected_cash


@dataclass(frozen=True)
class Account:
    """Estado de cuenta del paciente [POR CONFIRMAR, D-33]: lo realizado del plan de
    tratamiento frente a lo pagado. Un saldo negativo es saldo a favor del paciente."""

    patient_id: UUID
    approved_total: Decimal
    completed_total: Decimal
    paid_total: Decimal

    @property
    def balance(self) -> Decimal:
        return self.completed_total - self.paid_total


@dataclass(frozen=True)
class ReceiptView:
    """Lo que se imprime en el comprobante."""

    payment: Payment
    patient_name: str
    patient_cedula: str
    received_by_name: str
