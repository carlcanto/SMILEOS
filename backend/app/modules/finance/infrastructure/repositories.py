from dataclasses import fields
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.agenda.infrastructure.orm import AppointmentRecord
from app.modules.clinical.infrastructure.orm import PlanItemRecord, TreatmentPlanRecord
from app.modules.finance.domain.entities import (
    ZERO,
    CashClosure,
    Payment,
    PaymentMethod,
    ReceiptView,
)
from app.modules.finance.infrastructure.orm import CashClosureRecord, PaymentRecord
from app.modules.identity.infrastructure.orm import UserRecord
from app.modules.patients.infrastructure.orm import PatientRecord

_PAYMENT_FIELDS = [f.name for f in fields(Payment) if f.name != "method"]
_CLOSURE_FIELDS = [f.name for f in fields(CashClosure) if f.name != "by_method"]

# Clave del candado de Postgres que pone en fila los cierres de caja (pg_advisory_xact_lock).
# Es un número fijo cualquiera; solo tiene que ser el mismo en todas las instancias.
CASH_CLOSURE_LOCK_KEY = 5_301_001


def _payment(record: PaymentRecord) -> Payment:
    values: dict[str, Any] = {name: getattr(record, name) for name in _PAYMENT_FIELDS}
    return Payment(method=PaymentMethod(record.method), **values)


def _closure(record: CashClosureRecord) -> CashClosure:
    values: dict[str, Any] = {name: getattr(record, name) for name in _CLOSURE_FIELDS}
    by_method = {key: Decimal(value) for key, value in (record.by_method or {}).items()}
    return CashClosure(by_method=by_method, **values)


class SqlPaymentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, payment_id: UUID, *, for_update: bool = False) -> Payment | None:
        record = await self._session.get(
            PaymentRecord, payment_id, with_for_update=for_update, populate_existing=for_update
        )
        return _payment(record) if record else None

    async def get_by_key(self, idempotency_key: str) -> Payment | None:
        record = await self._session.scalar(
            select(PaymentRecord).where(PaymentRecord.idempotency_key == idempotency_key)
        )
        return _payment(record) if record else None

    async def insert_if_absent(self, payment: Payment) -> Payment | None:
        values = {
            name: getattr(payment, name)
            for name in _PAYMENT_FIELDS
            if name not in {"receipt_number", "cash_closure_id"}
        }
        values["method"] = payment.method.value
        statement = (
            insert(PaymentRecord)
            .values(**values)
            .on_conflict_do_nothing(index_elements=["idempotency_key"])
            .returning(PaymentRecord.receipt_number)
        )
        number = (await self._session.execute(statement)).scalar_one_or_none()
        if number is None:
            return None
        payment.receipt_number = number
        return payment

    async def save_void(self, payment: Payment) -> None:
        await self._session.execute(
            update(PaymentRecord)
            .where(PaymentRecord.id == payment.id)
            .values(
                voided_at=payment.voided_at,
                voided_by=payment.voided_by,
                void_reason=payment.void_reason,
            )
        )

    async def find(
        self,
        *,
        patient_id: UUID | None = None,
        closure_id: UUID | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        method: PaymentMethod | None = None,
        include_voided: bool = True,
    ) -> list[Payment]:
        statement = select(PaymentRecord)
        if patient_id is not None:
            statement = statement.where(PaymentRecord.patient_id == patient_id)
        if closure_id is not None:
            statement = statement.where(PaymentRecord.cash_closure_id == closure_id)
        if start is not None:
            statement = statement.where(PaymentRecord.received_at >= start)
        if end is not None:
            statement = statement.where(PaymentRecord.received_at < end)
        if method is not None:
            statement = statement.where(PaymentRecord.method == method.value)
        if not include_voided:
            statement = statement.where(PaymentRecord.voided_at.is_(None))
        statement = statement.order_by(PaymentRecord.receipt_number)
        return [_payment(r) for r in await self._session.scalars(statement)]

    async def open_payments(self) -> list[Payment]:
        statement = (
            select(PaymentRecord)
            .where(PaymentRecord.cash_closure_id.is_(None))
            .order_by(PaymentRecord.receipt_number)
        )
        return [_payment(r) for r in await self._session.scalars(statement)]

    async def claim_open(self, closure_id: UUID, cutoff: datetime) -> list[Payment]:
        # Los cierres van de a uno: dos UPDATE simultáneos pueden tomar las mismas filas en
        # distinto orden (una anulación mueve la fila de lugar) y Postgres aborta uno por
        # bloqueo mutuo. El candado se suelta solo al terminar la transacción. El cierre que
        # espera corre su UPDATE después, ya sin cobros abiertos, y responde nothing_to_close.
        # Una anulación bloquea un solo cobro, así que con un único cierre no hay ciclo: el
        # cierre la espera y, al reevaluar la condición, cuenta el cobro como anulado.
        await self._session.execute(select(func.pg_advisory_xact_lock(CASH_CLOSURE_LOCK_KEY)))
        statement = (
            update(PaymentRecord)
            .where(
                PaymentRecord.cash_closure_id.is_(None),
                PaymentRecord.received_at <= cutoff,
            )
            .values(cash_closure_id=closure_id)
            .returning(PaymentRecord)
            .execution_options(synchronize_session=False)
        )
        records = (await self._session.scalars(statement)).all()
        return sorted((_payment(r) for r in records), key=lambda p: p.receipt_number)

    async def receipt_view(self, payment_id: UUID) -> ReceiptView | None:
        row = (
            await self._session.execute(
                select(
                    PaymentRecord,
                    PatientRecord.first_name,
                    PatientRecord.last_name,
                    PatientRecord.cedula,
                    UserRecord.full_name,
                )
                .join(PatientRecord, PatientRecord.id == PaymentRecord.patient_id)
                .join(UserRecord, UserRecord.id == PaymentRecord.received_by)
                .where(PaymentRecord.id == payment_id)
            )
        ).one_or_none()
        if row is None:
            return None
        record, first_name, last_name, cedula, receiver = row
        return ReceiptView(
            payment=_payment(record),
            patient_name=f"{first_name} {last_name}",
            patient_cedula=cedula,
            received_by_name=receiver,
        )

    async def paid_total(self, patient_id: UUID) -> Decimal:
        total = await self._session.scalar(
            select(func.coalesce(func.sum(PaymentRecord.amount), 0)).where(
                PaymentRecord.patient_id == patient_id, PaymentRecord.voided_at.is_(None)
            )
        )
        return Decimal(total or 0).quantize(ZERO)


class SqlClosureRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def _values(self, closure: CashClosure) -> dict[str, Any]:
        values = {name: getattr(closure, name) for name in _CLOSURE_FIELDS}
        values["by_method"] = {key: str(value) for key, value in closure.by_method.items()}
        return values

    async def add(self, closure: CashClosure) -> None:
        self._session.add(CashClosureRecord(**self._values(closure)))
        await self._session.flush()

    async def save(self, closure: CashClosure) -> None:
        await self._session.execute(
            update(CashClosureRecord)
            .where(CashClosureRecord.id == closure.id)
            .values(**self._values(closure))
            .execution_options(synchronize_session=False)
        )

    async def get(self, closure_id: UUID) -> CashClosure | None:
        record = await self._session.get(CashClosureRecord, closure_id, populate_existing=True)
        return _closure(record) if record else None

    async def find(self, *, start: datetime | None, end: datetime | None) -> list[CashClosure]:
        statement = select(CashClosureRecord)
        if start is not None:
            statement = statement.where(CashClosureRecord.closed_at >= start)
        if end is not None:
            statement = statement.where(CashClosureRecord.closed_at < end)
        statement = statement.order_by(CashClosureRecord.closed_at.desc())
        return [_closure(r) for r in await self._session.scalars(statement)]


class SqlOwnership:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def appointment_patient(self, appointment_id: UUID) -> UUID | None:
        return await self._session.scalar(
            select(AppointmentRecord.patient_id).where(AppointmentRecord.id == appointment_id)
        )

    async def plan_item_patient(self, plan_item_id: UUID) -> UUID | None:
        return await self._session.scalar(
            select(TreatmentPlanRecord.patient_id)
            .join(PlanItemRecord, PlanItemRecord.plan_id == TreatmentPlanRecord.id)
            .where(PlanItemRecord.id == plan_item_id)
        )

    async def plan_totals(self, patient_id: UUID) -> tuple[Decimal, Decimal]:
        approved = func.coalesce(
            func.sum(PlanItemRecord.estimated_cost).filter(
                PlanItemRecord.status.in_(["aprobado", "en_proceso", "completado"])
            ),
            0,
        )
        completed = func.coalesce(
            func.sum(PlanItemRecord.estimated_cost).filter(PlanItemRecord.status == "completado"),
            0,
        )
        row = (
            await self._session.execute(
                select(approved, completed)
                .select_from(PlanItemRecord)
                .join(TreatmentPlanRecord, PlanItemRecord.plan_id == TreatmentPlanRecord.id)
                .where(TreatmentPlanRecord.patient_id == patient_id)
            )
        ).one()
        return Decimal(row[0]).quantize(ZERO), Decimal(row[1]).quantize(ZERO)
