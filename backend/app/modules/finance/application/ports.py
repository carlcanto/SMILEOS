from datetime import datetime
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from app.modules.finance.domain.entities import CashClosure, Payment, PaymentMethod, ReceiptView


class PaymentRepository(Protocol):
    async def get(self, payment_id: UUID, *, for_update: bool = False) -> Payment | None:
        """Con ``for_update`` bloquea la fila hasta el fin de la transacción."""
        ...

    async def get_by_key(self, idempotency_key: str) -> Payment | None: ...

    async def insert_if_absent(self, payment: Payment) -> Payment | None:
        """Inserta el cobro y le asigna el número de comprobante. Devuelve ``None`` si ya
        existe otro con la misma clave de idempotencia (otra petición ganó la carrera)."""
        ...

    async def save_void(self, payment: Payment) -> None: ...

    async def find(
        self,
        *,
        patient_id: UUID | None = None,
        closure_id: UUID | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        method: PaymentMethod | None = None,
        include_voided: bool = True,
    ) -> list[Payment]: ...

    async def open_payments(self) -> list[Payment]:
        """Cobros que todavía no entran en ningún cierre de caja."""
        ...

    async def claim_open(self, closure_id: UUID, cutoff: datetime) -> list[Payment]:
        """Asigna al cierre los cobros abiertos hasta ``cutoff`` y los devuelve. Bloquea
        esas filas: un cierre simultáneo no puede tomar los mismos cobros."""
        ...

    async def receipt_view(self, payment_id: UUID) -> ReceiptView | None: ...

    async def paid_total(self, patient_id: UUID) -> Decimal: ...


class ClosureRepository(Protocol):
    async def add(self, closure: CashClosure) -> None: ...

    async def save(self, closure: CashClosure) -> None: ...

    async def get(self, closure_id: UUID) -> CashClosure | None: ...

    async def find(self, *, start: datetime | None, end: datetime | None) -> list[CashClosure]: ...


class PatientChecker(Protocol):
    async def execute(self, patient_id: UUID) -> object:
        """Lanza ``patient_not_found`` si el paciente no existe o está borrado."""
        ...


class Ownership(Protocol):
    async def appointment_patient(self, appointment_id: UUID) -> UUID | None: ...

    async def plan_item_patient(self, plan_item_id: UUID) -> UUID | None: ...

    async def plan_totals(self, patient_id: UUID) -> tuple[Decimal, Decimal]:
        """(aprobado, realizado) de los planes de tratamiento del paciente."""
        ...


class ReceiptRenderer(Protocol):
    def render(self, view: ReceiptView) -> bytes: ...
