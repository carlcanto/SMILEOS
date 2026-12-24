"""Agenda: consultorios, horario semanal de cada odontólogo y citas.

Los odontólogos son usuarios con el rol ``odontologo`` (módulo de identidad); la agenda
no guarda una copia de ellos.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, tzinfo
from enum import StrEnum
from uuid import UUID, uuid4

from app.shared.domain import DomainError


class AppointmentStatus(StrEnum):
    PENDIENTE = "pendiente"
    CONFIRMADA = "confirmada"
    ATENDIDA = "atendida"
    NO_ASISTIO = "no_asistio"
    CANCELADA = "cancelada"
    REPROGRAMADA = "reprogramada"


# Estados que ocupan el horario: la base rechaza que dos de ellos se solapen.
BLOCKING_STATUSES = frozenset({AppointmentStatus.PENDIENTE, AppointmentStatus.CONFIRMADA})

# Cambios de estado permitidos con POST /status. Reprogramar tiene su propio endpoint
# porque además crea la cita nueva.
TRANSITIONS: dict[AppointmentStatus, frozenset[AppointmentStatus]] = {
    AppointmentStatus.PENDIENTE: frozenset(
        {AppointmentStatus.CONFIRMADA, AppointmentStatus.CANCELADA}
    ),
    AppointmentStatus.CONFIRMADA: frozenset(
        {
            AppointmentStatus.ATENDIDA,
            AppointmentStatus.NO_ASISTIO,
            AppointmentStatus.CANCELADA,
        }
    ),
}

# Ambos extremos de la cita se ajustan a este paso.
SLOT_MINUTES = 5
MAX_APPOINTMENT_MINUTES = 8 * 60
OTHER_REASON = "Otro"


@dataclass
class Room:
    name: str
    active: bool = True
    id: UUID = field(default_factory=uuid4)


@dataclass(frozen=True)
class ScheduleBlock:
    """Un bloque de atención semanal. ``weekday``: 0 lunes … 6 domingo (como Python)."""

    weekday: int
    start: time
    end: time


@dataclass
class Appointment:
    patient_id: UUID
    dentist_id: UUID
    starts_at: datetime
    ends_at: datetime
    created_by: UUID | None
    status: AppointmentStatus = AppointmentStatus.CONFIRMADA
    room_id: UUID | None = None
    reasons: list[str] = field(default_factory=list)
    other_reason: str | None = None
    treatment_type: str | None = None
    description: str | None = None
    observations: str | None = None
    cancel_reason: str | None = None
    reschedule_reason: str | None = None
    rescheduled_from_id: UUID | None = None
    id: UUID = field(default_factory=uuid4)

    @property
    def is_blocking(self) -> bool:
        return self.status in BLOCKING_STATUSES


EDITABLE_FIELDS = (
    "dentist_id",
    "room_id",
    "starts_at",
    "ends_at",
    "reasons",
    "other_reason",
    "treatment_type",
    "description",
    "observations",
)
TIME_FIELDS = frozenset({"dentist_id", "room_id", "starts_at", "ends_at"})


def validate_period(starts_at: datetime, ends_at: datetime) -> None:
    if starts_at.tzinfo is None or ends_at.tzinfo is None:
        raise DomainError("invalid_period", "Las horas deben indicar su zona horaria.")
    if ends_at <= starts_at:
        raise DomainError("invalid_period", "La cita debe terminar después de empezar.")
    if ends_at - starts_at > timedelta(minutes=MAX_APPOINTMENT_MINUTES):
        raise DomainError("invalid_period", "Una cita no puede durar más de 8 horas.")
    for moment in (starts_at, ends_at):
        if moment.second or moment.microsecond or moment.minute % SLOT_MINUTES:
            raise DomainError(
                "invalid_period", "Las horas de la cita van en múltiplos de 5 minutos."
            )


def validate_reasons(reasons: list[str], other_reason: str | None) -> None:
    if not reasons:
        raise DomainError("required_field", "Indique al menos un motivo de la cita.")
    if len(set(reasons)) != len(reasons):
        raise DomainError("invalid_reasons", "Un motivo no puede repetirse.")
    if OTHER_REASON in reasons and not other_reason:
        raise DomainError("required_field", "Describa el motivo cuando elige «Otro».")


def validate_schedule(blocks: list[ScheduleBlock]) -> None:
    for block in blocks:
        if not 0 <= block.weekday <= 6:
            raise DomainError("invalid_schedule", "El día de la semana va de 0 (lunes) a 6.")
        if block.end <= block.start:
            raise DomainError("invalid_schedule", "Cada bloque debe terminar después de empezar.")
    ordered = sorted(blocks, key=lambda b: (b.weekday, b.start))
    for previous, current in zip(ordered, ordered[1:], strict=False):
        if previous.weekday == current.weekday and current.start < previous.end:
            raise DomainError("invalid_schedule", "Dos bloques del mismo día se solapan.")


def free_slots(
    day: date,
    zone: tzinfo,
    blocks: list[ScheduleBlock],
    busy: list[tuple[datetime, datetime]],
    duration: timedelta,
    not_before: datetime,
) -> list[tuple[datetime, datetime]]:
    """Huecos de ``duration`` dentro del horario de ese día que no chocan con ``busy``.

    Los huecos empiezan en el inicio de cada bloque y avanzan de ``duration`` en
    ``duration``; los que ya pasaron (antes de ``not_before``) no se ofrecen.
    """
    slots: list[tuple[datetime, datetime]] = []
    for block in sorted(blocks, key=lambda b: b.start):
        if block.weekday != day.weekday():
            continue
        cursor = datetime.combine(day, block.start, tzinfo=zone)
        block_end = datetime.combine(day, block.end, tzinfo=zone)
        while cursor + duration <= block_end:
            end = cursor + duration
            overlaps = any(start < end and cursor < finish for start, finish in busy)
            if not overlaps and cursor >= not_before:
                slots.append((cursor, end))
            cursor = end
    return slots
