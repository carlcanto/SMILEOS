from typing import Protocol
from uuid import UUID

from app.modules.imaging.domain.entities import Image, ImageKind


class ImageRepository(Protocol):
    async def add(self, image: Image) -> None: ...

    async def get(self, image_id: UUID) -> Image | None: ...

    async def save(self, image: Image) -> None: ...

    async def list_for_patient(
        self, patient_id: UUID, *, kind: ImageKind | None, include_deleted: bool
    ) -> list[Image]: ...


class PatientChecker(Protocol):
    async def execute(self, patient_id: UUID) -> object:
        """Lanza ``patient_not_found`` si el paciente no existe o está borrado."""
        ...


class AppointmentOwner(Protocol):
    async def patient_of(self, appointment_id: UUID) -> UUID | None:
        """El paciente de la cita, o ``None`` si la cita no existe."""
        ...
