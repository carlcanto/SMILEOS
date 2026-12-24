from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol
from uuid import UUID

from app.modules.agenda.domain.entities import (
    Appointment,
    AppointmentStatus,
    Room,
    ScheduleBlock,
)


class RoomRepository(Protocol):
    async def get(self, room_id: UUID) -> Room | None: ...

    async def add(self, room: Room) -> None:
        """Lanza ``room_name_exists`` si el nombre ya está en uso."""
        ...

    async def save(self, room: Room) -> None: ...

    async def list_all(self, *, only_active: bool) -> list[Room]: ...


class ScheduleRepository(Protocol):
    async def get(self, dentist_id: UUID) -> list[ScheduleBlock]: ...

    async def replace(self, dentist_id: UUID, blocks: list[ScheduleBlock]) -> None: ...


@dataclass(frozen=True)
class PatientBrief:
    id: UUID
    full_name: str
    cedula: str
    record_number: int
    phone: str | None
    email: str | None
    birth_date: date | None


@dataclass(frozen=True)
class AppointmentView:
    """Lo que muestra la agenda: la cita con el nombre del paciente, del odontólogo y
    del consultorio."""

    appointment: Appointment
    patient: PatientBrief
    dentist_name: str
    room_name: str | None


class AppointmentRepository(Protocol):
    async def get(
        self, appointment_id: UUID, *, for_update: bool = False
    ) -> Appointment | None: ...

    async def add(self, appointment: Appointment) -> None:
        """Lanza ``dentist_busy``, ``room_busy`` o ``patient_busy`` si la base rechaza el
        solape, y ``already_rescheduled`` si la cita de origen ya se reprogramó."""
        ...

    async def save(self, appointment: Appointment) -> None:
        """Mismos errores que ``add``."""
        ...

    async def busy_periods(
        self, dentist_id: UUID, start: datetime, end: datetime
    ) -> list[tuple[datetime, datetime]]: ...

    async def view(self, appointment_id: UUID) -> AppointmentView | None: ...

    async def list_views(
        self,
        *,
        start: datetime,
        end: datetime,
        dentist_id: UUID | None,
        patient_id: UUID | None,
        statuses: list[AppointmentStatus] | None,
    ) -> list[AppointmentView]: ...


class DentistDirectory(Protocol):
    async def is_active_dentist(self, user_id: UUID) -> bool: ...


class PatientChecker(Protocol):
    async def execute(self, patient_id: UUID) -> object:
        """Lanza ``patient_not_found`` si el paciente no existe o está borrado."""
        ...
