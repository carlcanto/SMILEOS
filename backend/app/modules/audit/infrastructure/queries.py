"""Consulta de la bitácora: filtros y paginación por cursor (fecha e id), del más
reciente al más antiguo. Solo lee."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.domain.events import AuditEntry, AuditFilter
from app.modules.audit.infrastructure.orm import AuditLogRecord
from app.modules.identity.infrastructure.orm import UserRecord


class SqlAuditLog:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def find(
        self,
        criteria: AuditFilter,
        *,
        limit: int,
        before: tuple[datetime, UUID] | None = None,
    ) -> list[AuditEntry]:
        statement = select(AuditLogRecord, UserRecord.full_name).outerjoin(
            UserRecord, UserRecord.id == AuditLogRecord.actor_user_id
        )
        log = AuditLogRecord
        if criteria.since is not None:
            statement = statement.where(log.occurred_at >= criteria.since)
        if criteria.until is not None:
            statement = statement.where(log.occurred_at < criteria.until)
        if criteria.actor_user_id is not None:
            statement = statement.where(log.actor_user_id == criteria.actor_user_id)
        if criteria.action is not None:
            statement = statement.where(log.action == criteria.action)
        if criteria.entity_type is not None:
            statement = statement.where(log.entity_type == criteria.entity_type)
        if criteria.entity_id is not None:
            statement = statement.where(log.entity_id == criteria.entity_id)
        if before is not None:
            at, last_id = before
            statement = statement.where(
                or_(log.occurred_at < at, and_(log.occurred_at == at, log.id < last_id))
            )
        statement = statement.order_by(log.occurred_at.desc(), log.id.desc()).limit(limit)
        rows = (await self._session.execute(statement)).all()
        return [
            AuditEntry(
                id=record.id,
                occurred_at=record.occurred_at,
                actor_user_id=record.actor_user_id,
                actor_name=name,
                action=record.action,
                entity_type=record.entity_type,
                entity_id=record.entity_id,
                details=dict(record.details or {}),
                ip=record.ip,
                request_id=record.request_id,
            )
            for record, name in rows
        ]
