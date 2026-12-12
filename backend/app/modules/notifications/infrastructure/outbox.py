from uuid import UUID

from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.notifications.domain.messages import OutboxMessage, OutboxStatus
from app.modules.notifications.infrastructure.orm import OutboxRecord


class SqlOutbox:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def enqueue(self, message: OutboxMessage) -> None:
        self._session.add(
            OutboxRecord(
                id=message.id,
                kind=message.kind.value,
                aggregate_type=message.aggregate_type,
                aggregate_id=message.aggregate_id,
                payload=dict(message.payload),
                status=OutboxStatus.PENDING.value,
                attempts=0,
                available_at=message.available_at,
            )
        )
        await self._session.flush()

    async def cancel_pending(self, aggregate_type: str, aggregate_id: UUID) -> int:
        result = await self._session.execute(
            update(OutboxRecord)
            .where(
                OutboxRecord.aggregate_type == aggregate_type,
                OutboxRecord.aggregate_id == aggregate_id,
                OutboxRecord.status.in_([OutboxStatus.PENDING.value, OutboxStatus.FAILED.value]),
            )
            .values(status=OutboxStatus.CANCELLED.value, updated_at=func.now())
        )
        return int(getattr(result, "rowcount", 0) or 0)
