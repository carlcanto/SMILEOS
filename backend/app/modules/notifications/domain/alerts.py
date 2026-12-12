"""Alertas en pantalla para el personal: funcionan sin internet."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class AlertKind(StrEnum):
    APPOINTMENT_REMINDER = "appointment_reminder"
    NOTIFICATION_FAILED = "notification_failed"


@dataclass(frozen=True)
class ReminderView:
    """Lo necesario para avisar de una cita, leído al momento de enviar."""

    appointment_id: UUID
    status: str
    starts_at: datetime
    patient_id: UUID
    patient_first_name: str
    patient_last_name: str
    patient_email: str | None
    dentist_name: str
    patient_deleted: bool = False


@dataclass(frozen=True)
class AlertView:
    id: UUID
    kind: AlertKind
    created_at: datetime
    read_at: datetime | None
    outbox_id: UUID | None
    appointment: ReminderView | None
