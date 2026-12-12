"""Casos de uso de finanzas.

- Cobro idempotente: la misma ``Idempotency-Key`` nunca crea dos cobros. Si la petición
  se repite (doble clic, reintento por red) se devuelve el cobro ya creado.
- El número de comprobante lo da una secuencia de la base (identidad), nunca
  ``COUNT() + 1``: dos cobros simultáneos no pueden recibir el mismo número.
- El cierre de caja toma con bloqueo los cobros abiertos: dos cierres a la vez no
  cuentan el mismo cobro.
"""

from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from app.modules.audit.application.ports import AuditRecorder
from app.modules.audit.domain.events import AuditEvent
from app.modules.finance.application.ports import (
    ClosureRepository,
    Ownership,
    PatientChecker,
    PaymentRepository,
    ReceiptRenderer,
)
from app.modules.finance.domain.entities import (
    Account,
    CashClosure,
    Payment,
    PaymentMethod,
    Totals,
    summarize,
)
from app.shared.domain import DomainError, RequestContext
from app.shared.ports import Clock, UnitOfWork


@dataclass(frozen=True)
class FinanceDeps:
    payments: PaymentRepository
    closures: ClosureRepository
    patients: PatientChecker
    ownership: Ownership
    renderer: ReceiptRenderer
    audit: AuditRecorder
    uow: UnitOfWork
    clock: Clock


@dataclass(frozen=True)
class PaymentInput:
    patient_id: UUID
    amount: Decimal
    method: PaymentMethod
    concept: str
    idempotency_key: str
    reference: str | None = None
    notes: str | None = None
    appointment_id: UUID | None = None
    plan_item_id: UUID | None = None


@dataclass(frozen=True)
class PaymentResult:
    payment: Payment
    replayed: bool


def payment_not_found() -> DomainError:
    return DomainError("payment_not_found", "No existe un cobro con ese identificador.")


class _FinanceUseCase:
    def __init__(self, deps: FinanceDeps) -> None:
        self._d = deps

    async def _audit(
        self,
        action: str,
        actor_id: UUID,
        entity_type: str,
        entity_id: UUID,
        ctx: RequestContext,
        details: dict[str, object],
    ) -> None:
        # Solo identificadores, número de comprobante y forma de pago: nunca montos,
        # nombres ni conceptos (NORMAS, privacidad).
        await self._d.audit.record(
            AuditEvent(
                action=action,
                actor_user_id=actor_id,
                entity_type=entity_type,
                entity_id=str(entity_id),
                details=details,
                ip=ctx.ip,
                request_id=ctx.request_id,
            )
        )

    async def _payment(self, payment_id: UUID, *, for_update: bool = False) -> Payment:
        payment = await self._d.payments.get(payment_id, for_update=for_update)
        if payment is None:
            raise payment_not_found()
        return payment


class RegisterPayment(_FinanceUseCase):
    async def execute(
        self, actor_id: UUID, data: PaymentInput, ctx: RequestContext
    ) -> PaymentResult:
        candidate = Payment(
            id=uuid4(),
            patient_id=data.patient_id,
            amount=data.amount,
            method=data.method,
            concept=data.concept,
            idempotency_key=data.idempotency_key,
            received_by=actor_id,
            received_at=self._d.clock.now(),
            reference=data.reference,
            notes=data.notes,
            appointment_id=data.appointment_id,
            plan_item_id=data.plan_item_id,
        )
        # Repetición de una petición ya atendida: no se valida ni se cobra de nuevo.
        existing = await self._d.payments.get_by_key(data.idempotency_key)
        if existing is not None:
            return self._replay(existing, candidate)
        await self._check_links(data)
        created = await self._d.payments.insert_if_absent(candidate)
        if created is None:
            # Otra petición con la misma clave ganó la carrera entre la consulta y el
            # INSERT: se devuelve la suya.
            winner = await self._d.payments.get_by_key(data.idempotency_key)
            if winner is None:  # pragma: no cover - la fila existe si hubo conflicto
                raise DomainError("concurrent_conflict", "Intente de nuevo.")
            return self._replay(winner, candidate)
        await self._audit(
            "payment_registered",
            actor_id,
            "payment",
            created.id,
            ctx,
            {
                "patient_id": str(created.patient_id),
                "receipt_number": created.receipt_number,
                "method": created.method.value,
            },
        )
        await self._d.uow.commit()
        return PaymentResult(created, replayed=False)

    @staticmethod
    def _replay(existing: Payment, candidate: Payment) -> PaymentResult:
        if not existing.same_request(candidate):
            raise DomainError(
                "idempotency_key_reused",
                "Esa clave de idempotencia ya se usó para un cobro distinto.",
            )
        return PaymentResult(existing, replayed=True)

    async def _check_links(self, data: PaymentInput) -> None:
        await self._d.patients.execute(data.patient_id)
        if data.appointment_id is not None:
            owner = await self._d.ownership.appointment_patient(data.appointment_id)
            if owner is None:
                raise DomainError(
                    "appointment_not_found", "No existe una cita con ese identificador."
                )
            if owner != data.patient_id:
                raise DomainError(
                    "appointment_patient_mismatch", "La cita no corresponde a ese paciente."
                )
        if data.plan_item_id is not None:
            owner = await self._d.ownership.plan_item_patient(data.plan_item_id)
            if owner is None:
                raise DomainError(
                    "plan_item_not_found", "No existe ese elemento del plan de tratamiento."
                )
            if owner != data.patient_id:
                raise DomainError(
                    "plan_item_patient_mismatch",
                    "El elemento del plan no corresponde a ese paciente.",
                )


class GetPayment(_FinanceUseCase):
    async def execute(self, payment_id: UUID) -> Payment:
        return await self._payment(payment_id)


class ListPayments(_FinanceUseCase):
    async def execute(
        self,
        *,
        patient_id: UUID | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        method: PaymentMethod | None = None,
        include_voided: bool = True,
    ) -> list[Payment]:
        if start is not None and end is not None and end <= start:
            raise DomainError(
                "invalid_period", "El final del periodo debe ser posterior al inicio."
            )
        if patient_id is not None:
            await self._d.patients.execute(patient_id)
        return await self._d.payments.find(
            patient_id=patient_id,
            start=start,
            end=end,
            method=method,
            include_voided=include_voided,
        )


class VoidPayment(_FinanceUseCase):
    async def execute(
        self, actor_id: UUID, payment_id: UUID, reason: str, ctx: RequestContext
    ) -> Payment:
        # Con bloqueo: dos anulaciones a la vez, o una anulación y un cierre de caja,
        # no pueden decidir sobre el mismo cobro con datos viejos.
        payment = await self._payment(payment_id, for_update=True)
        if payment.voided:
            raise DomainError("payment_already_voided", "El cobro ya está anulado.")
        if payment.cash_closure_id is not None:
            raise DomainError(
                "payment_closed",
                "El cobro ya entró en un cierre de caja y no se puede anular.",
            )
        voided = replace(
            payment, voided_at=self._d.clock.now(), voided_by=actor_id, void_reason=reason
        )
        await self._d.payments.save_void(voided)
        await self._audit(
            "payment_voided",
            actor_id,
            "payment",
            payment.id,
            ctx,
            {"receipt_number": payment.receipt_number},
        )
        await self._d.uow.commit()
        return voided


class RenderReceipt(_FinanceUseCase):
    async def execute(self, payment_id: UUID) -> tuple[Payment, bytes]:
        view = await self._d.payments.receipt_view(payment_id)
        if view is None:
            raise payment_not_found()
        return view.payment, self._d.renderer.render(view)


class GetAccount(_FinanceUseCase):
    async def execute(self, patient_id: UUID) -> Account:
        await self._d.patients.execute(patient_id)
        approved, completed = await self._d.ownership.plan_totals(patient_id)
        paid = await self._d.payments.paid_total(patient_id)
        return Account(
            patient_id=patient_id,
            approved_total=approved,
            completed_total=completed,
            paid_total=paid,
        )


class PreviewClosure(_FinanceUseCase):
    """Lo que entraría al cierre si se cerrara la caja ahora."""

    async def execute(self) -> Totals:
        return summarize(await self._d.payments.open_payments())


class CloseCash(_FinanceUseCase):
    async def execute(
        self,
        actor_id: UUID,
        counted_cash: Decimal | None,
        notes: str | None,
        ctx: RequestContext,
    ) -> CashClosure:
        now = self._d.clock.now()
        closure = CashClosure(
            id=uuid4(), closed_by=actor_id, closed_at=now, counted_cash=counted_cash, notes=notes
        )
        await self._d.closures.add(closure)
        claimed = await self._d.payments.claim_open(closure.id, now)
        if not claimed:
            # Sin commit: la transacción se descarta junto con el cierre vacío.
            raise DomainError("nothing_to_close", "No hay cobros pendientes de cierre.")
        closure.apply(summarize(claimed))
        await self._d.closures.save(closure)
        await self._audit(
            "cash_closed",
            actor_id,
            "cash_closure",
            closure.id,
            ctx,
            {"payments_count": closure.payments_count, "voided_count": closure.voided_count},
        )
        await self._d.uow.commit()
        return closure


class GetClosure(_FinanceUseCase):
    async def execute(self, closure_id: UUID) -> tuple[CashClosure, list[Payment]]:
        closure = await self._d.closures.get(closure_id)
        if closure is None:
            raise DomainError("cash_closure_not_found", "No existe ese cierre de caja.")
        payments = await self._d.payments.find(closure_id=closure_id)
        return closure, payments


class ListClosures(_FinanceUseCase):
    async def execute(
        self, *, start: datetime | None = None, end: datetime | None = None
    ) -> list[CashClosure]:
        if start is not None and end is not None and end <= start:
            raise DomainError(
                "invalid_period", "El final del periodo debe ser posterior al inicio."
            )
        return await self._d.closures.find(start=start, end=end)
