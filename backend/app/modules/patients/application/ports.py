"""Puertos de pacientes: lo que los casos de uso piden a la persistencia."""

from typing import Protocol
from uuid import UUID

from app.modules.patients.domain.entities import (
    Consent,
    MedicalHistory,
    Patient,
    PatientStatus,
)


class PatientRepository(Protocol):
    async def get(self, patient_id: UUID, *, include_deleted: bool = False) -> Patient | None: ...

    async def add(self, patient: Patient) -> None:
        """Guarda y asigna ``record_number``.

        Lanza ``DomainError('cedula_already_exists')`` si otra ficha vigente tiene la cédula.
        """
        ...

    async def save(self, patient: Patient) -> None:
        """Igual que ``add`` respecto a la cédula duplicada."""
        ...

    async def search(
        self,
        *,
        query: str | None,
        status: PatientStatus | None,
        include_deleted: bool,
        page: int,
        per_page: int,
    ) -> tuple[list[Patient], int]: ...


class MedicalHistoryRepository(Protocol):
    async def get(self, patient_id: UUID) -> MedicalHistory | None: ...

    async def upsert(self, history: MedicalHistory) -> None: ...


class ConsentRepository(Protocol):
    async def add(self, consent: Consent) -> None: ...

    async def list_for_patient(self, patient_id: UUID) -> list[Consent]:
        """Del más reciente al más antiguo."""
        ...
