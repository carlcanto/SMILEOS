from typing import Protocol
from uuid import UUID

from app.modules.clinical.domain.entities import (
    Addendum,
    ChartKind,
    ChartVersion,
    ClinicalDocument,
    Evolution,
    PlanItem,
    Procedure,
    TreatmentPlan,
)
from app.shared.domain import RequestContext


class ProcedureRepository(Protocol):
    async def get(self, procedure_id: UUID) -> Procedure | None: ...

    async def add(self, procedure: Procedure) -> None:
        """Lanza ``procedure_code_exists`` si el código ya existe."""
        ...

    async def save(self, procedure: Procedure) -> None: ...

    async def list_all(self, *, only_active: bool) -> list[Procedure]: ...


class PlanRepository(Protocol):
    async def get(self, plan_id: UUID) -> TreatmentPlan | None:
        """El plan con sus ítems ordenados por posición."""
        ...

    async def list_for_patient(self, patient_id: UUID) -> list[TreatmentPlan]: ...

    async def add(self, plan: TreatmentPlan) -> None: ...

    async def save(self, plan: TreatmentPlan) -> None:
        """Guarda título y notas (no los ítems)."""
        ...

    async def get_item(self, item_id: UUID) -> PlanItem | None: ...

    async def add_item(self, item: PlanItem) -> None: ...

    async def save_item(self, item: PlanItem) -> None: ...

    async def delete_item(self, item_id: UUID) -> None: ...

    async def item_patient(self, item_id: UUID) -> UUID | None:
        """El paciente dueño del plan de ese ítem."""
        ...


class EvolutionRepository(Protocol):
    async def add(self, evolution: Evolution) -> None:
        """Lanza ``evolution_already_recorded`` si la cita ya tiene evolución."""
        ...

    async def get(self, evolution_id: UUID) -> Evolution | None: ...

    async def list_for_patient(self, patient_id: UUID) -> list[Evolution]: ...

    async def add_addendum(self, addendum: Addendum) -> None: ...


class DocumentRepository(Protocol):
    async def add(self, document: ClinicalDocument) -> None: ...

    async def get(
        self, document_id: UUID, *, for_update: bool = False
    ) -> ClinicalDocument | None: ...

    async def save(self, document: ClinicalDocument) -> None: ...

    async def list_for_patient(self, patient_id: UUID) -> list[ClinicalDocument]: ...


class ChartRepository(Protocol):
    async def add(self, version: ChartVersion) -> None: ...

    async def latest(self, kind: ChartKind, patient_id: UUID) -> ChartVersion | None: ...

    async def history(self, kind: ChartKind, patient_id: UUID) -> list[ChartVersion]:
        """Todas las versiones, de la más reciente a la más antigua."""
        ...

    async def get(self, version_id: UUID) -> ChartVersion | None: ...


class PatientChecker(Protocol):
    async def execute(self, patient_id: UUID) -> object:
        """Lanza ``patient_not_found`` si el paciente no existe o está borrado."""
        ...


class AppointmentOwner(Protocol):
    async def patient_of(self, appointment_id: UUID) -> UUID | None:
        """Paciente de la cita, o ``None`` si la cita no existe."""
        ...


class AppointmentAttendance(Protocol):
    async def execute(
        self, actor_id: UUID, appointment_id: UUID, patient_id: UUID, ctx: RequestContext
    ) -> None:
        """Marca la cita como atendida dentro de la transacción en curso (sin confirmar)."""
        ...
