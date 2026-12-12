"""Adaptadores SQL del worker: tomar mensajes, leer la cita, crear alertas, marcar."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.agenda.infrastructure.orm import AppointmentRecord
from app.modules.audit.domain.events import AuditEvent
from app.modules.audit.infrastructure.recorder import SqlAuditRecorder
from app.modules.identity.infrastructure.orm import UserRecord
from app.modules.notifications.application.ports import DeliveryUnit
from app.modules.notifications.domain.alerts import AlertKind, ReminderView
from app.modules.notifications.domain.messages import OutboxStatus, QueuedMessage
from app.modules.notifications.infrastructure.orm import OutboxRecord, StaffAlertRecord
from app.modules.patients.infrastructure.orm import PatientRecord

DUE = (OutboxStatus.PENDING.value, OutboxStatus.FAILED.value)


async def read_reminder(session: AsyncSession, appointment_id: UUID) -> ReminderView | None:
    row = (
        await session.execute(
            select(
                AppointmentRecord.id,
                AppointmentRecord.status,
                AppointmentRecord.starts_at,
                PatientRecord.id,
                PatientRecord.first_name,
                PatientRecord.last_name,
                PatientRecord.email,
                UserRecord.full_name,
                PatientRecord.deleted_at,
            )
            .join(PatientRecord, PatientRecord.id == AppointmentRecord.patient_id)
            .join(UserRecord, UserRecord.id == AppointmentRecord.dentist_id)
            .where(AppointmentRecord.id == appointment_id)
        )
    ).one_or_none()
    if row is None:
        return None
    return ReminderView(
        appointment_id=row[0],
        status=row[1],
        starts_at=row[2],
        patient_id=row[3],
        patient_first_name=row[4],
        patient_last_name=row[5],
        patient_email=row[6],
        dentist_name=row[7],
        patient_deleted=row[8] is not None,
    )


class SqlDeliveryUnit(DeliveryUnit):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._audit = SqlAuditRecorder(session)

    async def claim_next(self, now: datetime) -> QueuedMessage | None:
        record = await self._session.scalar(
            select(OutboxRecord)
            .where(OutboxRecord.status.in_(DUE), OutboxRecord.available_at <= now)
            .order_by(OutboxRecord.available_at, OutboxRecord.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if record is None:
            return None
        return QueuedMessage(
            id=record.id,
            kind=record.kind,
            aggregate_type=record.aggregate_type,
            aggregate_id=record.aggregate_id,
            payload=dict(record.payload or {}),
            attempts=record.attempts,
        )

    async def reminder(self, appointment_id: UUID) -> ReminderView | None:
        return await read_reminder(self._session, appointment_id)

    async def add_alert(
        self,
        kind: AlertKind,
        *,
        outbox_id: UUID,
        appointment_id: UUID | None,
        now: datetime,
    ) -> None:
        await self._session.execute(
            insert(StaffAlertRecord)
            .values(
                kind=kind.value,
                outbox_id=outbox_id,
                appointment_id=appointment_id,
                created_at=now,
            )
            .on_conflict_do_nothing(constraint="uq_staff_alerts_outbox_kind")
        )

    async def finish(
        self,
        message_id: UUID,
        *,
        status: OutboxStatus,
        attempts: int,
        available_at: datetime | None,
        last_error: str | None,
        result: dict[str, Any],
        now: datetime,
    ) -> None:
        values: dict[str, Any] = {
            "status": status.value,
            "attempts": attempts,
            "last_error": last_error,
            "result": result,
            "updated_at": now,
        }
        if available_at is not None:
            values["available_at"] = available_at
        if status is OutboxStatus.SENT:
            values["sent_at"] = now
        await self._session.execute(
            update(OutboxRecord).where(OutboxRecord.id == message_id).values(**values)
        )

    async def audit(self, action: str, message: QueuedMessage, details: dict[str, object]) -> None:
        await self._audit.record(
            AuditEvent(
                action=action,
                entity_type="notification",
                entity_id=str(message.id),
                details=details,
            )
        )

    async def commit(self) -> None:
        await self._session.commit()


def delivery_units(factory: async_sessionmaker[AsyncSession]) -> Any:
    """Fábrica de unidades de trabajo para ``OutboxProcessor`` (una sesión por mensaje)."""

    @asynccontextmanager
    async def unit() -> AsyncIterator[SqlDeliveryUnit]:
        async with factory() as session:
            yield SqlDeliveryUnit(session)

    return unit
