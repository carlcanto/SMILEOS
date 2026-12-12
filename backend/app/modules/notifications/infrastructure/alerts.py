"""Lectura de alertas en pantalla y de la cola, para la API."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.notifications.domain.alerts import AlertKind, AlertView
from app.modules.notifications.infrastructure.delivery import read_reminder
from app.modules.notifications.infrastructure.orm import OutboxRecord, StaffAlertRecord


class SqlAlerts:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list(self, *, unread_only: bool, limit: int) -> list[AlertView]:
        statement = select(StaffAlertRecord)
        if unread_only:
            statement = statement.where(StaffAlertRecord.read_at.is_(None))
        statement = statement.order_by(StaffAlertRecord.created_at.desc()).limit(limit)
        views = []
        for record in await self._session.scalars(statement):
            appointment = (
                await read_reminder(self._session, record.appointment_id)
                if record.appointment_id
                else None
            )
            views.append(
                AlertView(
                    id=record.id,
                    kind=AlertKind(record.kind),
                    created_at=record.created_at,
                    read_at=record.read_at,
                    outbox_id=record.outbox_id,
                    appointment=appointment,
                )
            )
        return views

    async def unread_count(self) -> int:
        count = await self._session.scalar(
            select(func.count())
            .select_from(StaffAlertRecord)
            .where(StaffAlertRecord.read_at.is_(None))
        )
        return int(count or 0)

    async def mark_read(self, alert_id: UUID | None, user_id: UUID, now: datetime) -> int:
        statement = update(StaffAlertRecord).where(StaffAlertRecord.read_at.is_(None))
        if alert_id is not None:
            statement = statement.where(StaffAlertRecord.id == alert_id)
        result = await self._session.execute(statement.values(read_at=now, read_by=user_id))
        return int(getattr(result, "rowcount", 0) or 0)

    async def exists(self, alert_id: UUID) -> bool:
        return await self._session.get(StaffAlertRecord, alert_id) is not None


class SqlQueueMonitor:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list(self, *, status: str | None, limit: int) -> list[OutboxRecord]:
        statement = select(OutboxRecord)
        if status is not None:
            statement = statement.where(OutboxRecord.status == status)
        statement = statement.order_by(OutboxRecord.created_at.desc()).limit(limit)
        return list(await self._session.scalars(statement))

    async def counts(self) -> dict[str, int]:
        rows = await self._session.execute(
            select(OutboxRecord.status, func.count()).group_by(OutboxRecord.status)
        )
        return {status: int(count) for status, count in rows.all()}

    async def get(self, message_id: UUID) -> OutboxRecord | None:
        return await self._session.get(OutboxRecord, message_id)

    async def requeue(self, message_id: UUID, now: datetime) -> None:
        await self._session.execute(
            update(OutboxRecord)
            .where(OutboxRecord.id == message_id)
            .values(status="pending", available_at=now, attempts=0, updated_at=now)
        )
