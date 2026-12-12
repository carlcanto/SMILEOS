from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

from app.modules.finance.domain.entities import (
    Account,
    CashClosure,
    Payment,
    PaymentMethod,
    Totals,
)
from app.shared.schemas import OptText120, OptText2000, Reason500

Amount = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]
Concept = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class PaymentIn(BaseModel):
    patient_id: UUID
    amount: Amount
    method: PaymentMethod
    concept: Concept
    reference: OptText120 = None
    notes: OptText2000 = None
    appointment_id: UUID | None = None
    plan_item_id: UUID | None = None


class PaymentOut(BaseModel):
    id: UUID
    receipt_number: int
    receipt_code: str
    patient_id: UUID
    amount: Decimal
    method: PaymentMethod
    concept: str
    reference: str | None
    notes: str | None
    appointment_id: UUID | None
    plan_item_id: UUID | None
    received_by: UUID
    received_at: datetime
    cash_closure_id: UUID | None
    voided_at: datetime | None
    voided_by: UUID | None
    void_reason: str | None
    receipt_url: str

    @classmethod
    def build(cls, payment: Payment) -> "PaymentOut":
        return cls(
            id=payment.id,
            receipt_number=payment.receipt_number,
            receipt_code=payment.receipt_code,
            patient_id=payment.patient_id,
            amount=payment.amount,
            method=payment.method,
            concept=payment.concept,
            reference=payment.reference,
            notes=payment.notes,
            appointment_id=payment.appointment_id,
            plan_item_id=payment.plan_item_id,
            received_by=payment.received_by,
            received_at=payment.received_at,
            cash_closure_id=payment.cash_closure_id,
            voided_at=payment.voided_at,
            voided_by=payment.voided_by,
            void_reason=payment.void_reason,
            receipt_url=f"/api/v1/payments/{payment.id}/receipt",
        )


class VoidIn(BaseModel):
    reason: Reason500


class AccountOut(BaseModel):
    patient_id: UUID
    approved_total: Decimal
    completed_total: Decimal
    paid_total: Decimal
    balance: Decimal

    @classmethod
    def build(cls, account: Account) -> "AccountOut":
        return cls(
            patient_id=account.patient_id,
            approved_total=account.approved_total,
            completed_total=account.completed_total,
            paid_total=account.paid_total,
            balance=account.balance,
        )


class TotalsOut(BaseModel):
    payments_count: int
    voided_count: int
    total: Decimal
    by_method: dict[str, Decimal]
    expected_cash: Decimal
    period_start: datetime | None
    period_end: datetime | None

    @classmethod
    def build(cls, totals: Totals) -> "TotalsOut":
        return cls(
            payments_count=totals.payments_count,
            voided_count=totals.voided_count,
            total=totals.total,
            by_method=totals.by_method,
            expected_cash=totals.expected_cash,
            period_start=totals.period_start,
            period_end=totals.period_end,
        )


class CloseCashIn(BaseModel):
    counted_cash: Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)] | None = None
    notes: OptText2000 = None


class ClosureOut(TotalsOut):
    id: UUID
    closed_by: UUID
    closed_at: datetime
    counted_cash: Decimal | None
    difference: Decimal | None
    notes: str | None
    payments: list[PaymentOut] | None = None

    @classmethod
    def from_closure(
        cls, closure: CashClosure, payments: list[Payment] | None = None
    ) -> "ClosureOut":
        return cls(
            id=closure.id,
            closed_by=closure.closed_by,
            closed_at=closure.closed_at,
            payments_count=closure.payments_count,
            voided_count=closure.voided_count,
            total=closure.total,
            by_method=closure.by_method,
            expected_cash=closure.expected_cash,
            counted_cash=closure.counted_cash,
            difference=closure.difference,
            period_start=closure.period_start,
            period_end=closure.period_end,
            notes=closure.notes,
            payments=[PaymentOut.build(p) for p in payments] if payments is not None else None,
        )
