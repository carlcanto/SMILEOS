from datetime import datetime
from typing import Annotated, Any
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel, StringConstraints

from app.modules.notifications.domain.alerts import AlertKind, AlertView
from app.modules.notifications.infrastructure.orm import OutboxRecord

EmailAddress = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"),
]


class AlertAppointmentOut(BaseModel):
    id: UUID
    starts_at: datetime
    status: str
    patient_id: UUID
    patient_name: str
    dentist_name: str


class AlertOut(BaseModel):
    id: UUID
    kind: AlertKind
    message: str
    created_at: datetime
    read_at: datetime | None
    appointment: AlertAppointmentOut | None

    @classmethod
    def build(cls, alert: AlertView, timezone: str) -> "AlertOut":
        appointment = None
        detail = ""
        if alert.appointment is not None:
            view = alert.appointment
            name = f"{view.patient_first_name} {view.patient_last_name}"
            local = view.starts_at.astimezone(ZoneInfo(timezone))
            detail = f" de {name} el {local:%d/%m %H:%M} con {view.dentist_name}"
            appointment = AlertAppointmentOut(
                id=view.appointment_id,
                starts_at=view.starts_at,
                status=view.status,
                patient_id=view.patient_id,
                patient_name=name,
                dentist_name=view.dentist_name,
            )
        if alert.kind is AlertKind.APPOINTMENT_REMINDER:
            message = f"Recordatorio: cita{detail}." if detail else "Recordatorio de cita."
        else:
            message = (
                f"No se pudo enviar el aviso de la cita{detail}."
                if detail
                else "No se pudo enviar una notificación."
            )
        return cls(
            id=alert.id,
            kind=alert.kind,
            message=message,
            created_at=alert.created_at,
            read_at=alert.read_at,
            appointment=appointment,
        )


class AlertsOut(BaseModel):
    unread: int
    items: list[AlertOut]


class OutboxOut(BaseModel):
    """Un mensaje de la cola. No incluye ``payload`` (puede tener una dirección)."""

    id: UUID
    kind: str
    aggregate_type: str
    aggregate_id: UUID
    status: str
    attempts: int
    available_at: datetime
    last_error: str | None
    result: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    sent_at: datetime | None

    @classmethod
    def build(cls, record: OutboxRecord) -> "OutboxOut":
        return cls(
            id=record.id,
            kind=record.kind,
            aggregate_type=record.aggregate_type,
            aggregate_id=record.aggregate_id,
            status=record.status,
            attempts=record.attempts,
            available_at=record.available_at,
            last_error=record.last_error,
            result=dict(record.result or {}),
            created_at=record.created_at,
            updated_at=record.updated_at,
            sent_at=record.sent_at,
        )


class QueueOut(BaseModel):
    counts: dict[str, int]
    items: list[OutboxOut]


class TestEmailIn(BaseModel):
    to: EmailAddress


class MarkedOut(BaseModel):
    marked: int


class QueuedOut(BaseModel):
    id: UUID
