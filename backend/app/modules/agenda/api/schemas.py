from datetime import date, datetime, time
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field

from app.modules.agenda.application.ports import AppointmentView
from app.modules.agenda.domain.entities import (
    Appointment,
    AppointmentStatus,
    Room,
    ScheduleBlock,
)
from app.shared.domain import DomainError
from app.shared.schemas import (
    Name60,
    OptText120,
    OptText200,
    OptText500,
    OptText2000,
    Reason500,
)

Reasons = Annotated[list[Name60], Field(max_length=10)]


class RoomIn(BaseModel):
    name: Name60


class RoomPatch(BaseModel):
    name: Name60 | None = None
    active: bool | None = None


class RoomOut(BaseModel):
    id: UUID
    name: str
    active: bool

    @classmethod
    def from_room(cls, room: Room) -> "RoomOut":
        return cls(id=room.id, name=room.name, active=room.active)


class BlockIn(BaseModel):
    weekday: Annotated[int, Field(ge=0, le=6, description="0 lunes … 6 domingo")]
    start: time
    end: time

    def to_block(self) -> ScheduleBlock:
        return ScheduleBlock(self.weekday, self.start, self.end)


class ScheduleIn(BaseModel):
    blocks: Annotated[list[BlockIn], Field(max_length=50)]


class BlockOut(BaseModel):
    weekday: int
    start: time
    end: time


class ScheduleOut(BaseModel):
    dentist_id: UUID
    blocks: list[BlockOut]

    @classmethod
    def build(cls, dentist_id: UUID, blocks: list[ScheduleBlock]) -> "ScheduleOut":
        return cls(
            dentist_id=dentist_id,
            blocks=[BlockOut(weekday=b.weekday, start=b.start, end=b.end) for b in blocks],
        )


class SlotOut(BaseModel):
    starts_at: datetime
    ends_at: datetime


class AvailabilityOut(BaseModel):
    dentist_id: UUID
    date: date
    duration_minutes: int
    slots: list[SlotOut]


class CreateAppointmentRequest(BaseModel):
    patient_id: UUID
    dentist_id: UUID
    room_id: UUID | None = None
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    status: Literal["pendiente", "confirmada"] = "confirmada"
    reasons: Reasons
    other_reason: OptText200 = None
    treatment_type: OptText120 = None
    description: OptText2000 = None
    observations: OptText2000 = None

    def to_appointment(self, created_by: UUID) -> Appointment:
        return Appointment(
            patient_id=self.patient_id,
            dentist_id=self.dentist_id,
            room_id=self.room_id,
            starts_at=self.starts_at,
            ends_at=self.ends_at,
            status=AppointmentStatus(self.status),
            reasons=list(self.reasons),
            other_reason=self.other_reason,
            treatment_type=self.treatment_type,
            description=self.description,
            observations=self.observations,
            created_by=created_by,
        )


_REQUIRED_ON_UPDATE = ("dentist_id", "starts_at", "ends_at", "reasons")


class UpdateAppointmentRequest(BaseModel):
    """Solo se cambian los campos enviados. ``room_id: null`` deja la cita sin consultorio."""

    dentist_id: UUID | None = None
    room_id: UUID | None = None
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    reasons: Reasons | None = None
    other_reason: OptText200 = None
    treatment_type: OptText120 = None
    description: OptText2000 = None
    observations: OptText2000 = None

    def changes(self) -> dict[str, Any]:
        values = self.model_dump(exclude_unset=True)
        for name in _REQUIRED_ON_UPDATE:
            if name in values and values[name] is None:
                raise DomainError("required_field", f"El campo {name} no puede quedar vacío.")
        return values


class ChangeStatusRequest(BaseModel):
    status: AppointmentStatus
    reason: OptText500 = None


class RescheduleRequest(BaseModel):
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    dentist_id: UUID | None = None
    room_id: UUID | None = Field(
        default=None, description="Si no se envía, se conserva el consultorio de la cita."
    )
    reason: Reason500


class PatientBriefOut(BaseModel):
    id: UUID
    full_name: str
    cedula: str
    record_number: int
    phone: str | None
    email: str | None
    birth_date: date | None


class PersonOut(BaseModel):
    id: UUID
    full_name: str


class RoomRefOut(BaseModel):
    id: UUID
    name: str


class AppointmentOut(BaseModel):
    id: UUID
    status: AppointmentStatus
    starts_at: datetime
    ends_at: datetime
    patient: PatientBriefOut
    dentist: PersonOut
    room: RoomRefOut | None
    reasons: list[str]
    other_reason: str | None
    treatment_type: str | None
    description: str | None
    observations: str | None
    cancel_reason: str | None
    reschedule_reason: str | None
    rescheduled_from_id: UUID | None

    @classmethod
    def from_view(cls, view: AppointmentView) -> "AppointmentOut":
        a = view.appointment
        p = view.patient
        return cls(
            id=a.id,
            status=a.status,
            starts_at=a.starts_at,
            ends_at=a.ends_at,
            patient=PatientBriefOut(
                id=p.id,
                full_name=p.full_name,
                cedula=p.cedula,
                record_number=p.record_number,
                phone=p.phone,
                email=p.email,
                birth_date=p.birth_date,
            ),
            dentist=PersonOut(id=a.dentist_id, full_name=view.dentist_name),
            room=(
                RoomRefOut(id=a.room_id, name=view.room_name)
                if a.room_id is not None and view.room_name is not None
                else None
            ),
            reasons=a.reasons,
            other_reason=a.other_reason,
            treatment_type=a.treatment_type,
            description=a.description,
            observations=a.observations,
            cancel_reason=a.cancel_reason,
            reschedule_reason=a.reschedule_reason,
            rescheduled_from_id=a.rescheduled_from_id,
        )
