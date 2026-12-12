"""Raíz de composición de notificaciones: el procesador de la cola (worker) y la fachada
que usa la API para alertas en pantalla y monitoreo de la cola."""

from datetime import timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.audit.domain.events import AuditEvent
from app.modules.audit.infrastructure.recorder import SqlAuditRecorder
from app.modules.notifications.application.ports import EmailChannel
from app.modules.notifications.application.processor import ClinicInfo, OutboxProcessor
from app.modules.notifications.domain.alerts import AlertView
from app.modules.notifications.domain.messages import (
    MessageKind,
    OutboxMessage,
    OutboxStatus,
    RetryPolicy,
)
from app.modules.notifications.infrastructure.alerts import SqlAlerts, SqlQueueMonitor
from app.modules.notifications.infrastructure.delivery import delivery_units
from app.modules.notifications.infrastructure.orm import OutboxRecord
from app.modules.notifications.infrastructure.outbox import SqlOutbox
from app.modules.notifications.infrastructure.smtp import build_email_channel
from app.shared.config import Settings
from app.shared.domain import DomainError, RequestContext
from app.shared.infrastructure import SystemClock
from app.shared.ports import Clock

_CLOCK = SystemClock()


def make_processor(
    settings: Settings,
    factory: async_sessionmaker[AsyncSession],
    *,
    email: EmailChannel | None = None,
    clock: Clock | None = None,
) -> OutboxProcessor:
    return OutboxProcessor(
        delivery_units(factory),
        email if email is not None else build_email_channel(settings),
        clock or _CLOCK,
        ClinicInfo(
            name=settings.clinic_name,
            phone=settings.clinic_phone,
            timezone=settings.clinic_timezone,
        ),
        RetryPolicy(
            max_attempts=settings.notification_max_attempts,
            base=timedelta(seconds=settings.notification_retry_base_seconds),
            cap=timedelta(seconds=settings.notification_retry_max_seconds),
        ),
    )


class Notifications:
    """Lo que la API necesita: alertas en pantalla y la cola vista por un administrador."""

    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._alerts = SqlAlerts(session)
        self._queue = SqlQueueMonitor(session)
        self._audit = SqlAuditRecorder(session)

    async def alerts(self, *, unread_only: bool, limit: int) -> tuple[int, list[AlertView]]:
        return await self._alerts.unread_count(), await self._alerts.list(
            unread_only=unread_only, limit=limit
        )

    async def mark_read(self, alert_id: UUID, user_id: UUID) -> None:
        if not await self._alerts.exists(alert_id):
            raise DomainError("alert_not_found", "No existe esa alerta.")
        await self._alerts.mark_read(alert_id, user_id, _CLOCK.now())
        await self._session.commit()

    async def mark_all_read(self, user_id: UUID) -> int:
        marked = await self._alerts.mark_read(None, user_id, _CLOCK.now())
        await self._session.commit()
        return marked

    async def queue(
        self, *, status: OutboxStatus | None, limit: int
    ) -> tuple[dict[str, int], list[OutboxRecord]]:
        status_value = status.value if status else None
        return await self._queue.counts(), await self._queue.list(status=status_value, limit=limit)

    async def retry(self, message_id: UUID, actor_id: UUID, ctx: RequestContext) -> OutboxRecord:
        record = await self._queue.get(message_id)
        if record is None:
            raise DomainError("notification_not_found", "No existe ese mensaje en la cola.")
        if record.status not in (OutboxStatus.DEAD.value, OutboxStatus.FAILED.value):
            raise DomainError(
                "notification_not_retryable",
                "Solo se reintentan mensajes fallidos o muertos.",
            )
        await self._queue.requeue(message_id, _CLOCK.now())
        await self._audit.record(
            AuditEvent(
                action="notification_requeued",
                actor_user_id=actor_id,
                entity_type="notification",
                entity_id=str(message_id),
                details={"kind": record.kind, "previous_status": record.status},
                ip=ctx.ip,
                request_id=ctx.request_id,
            )
        )
        await self._session.commit()
        await self._session.refresh(record)
        return record

    async def test_email(self, to: str, actor_id: UUID, ctx: RequestContext) -> UUID:
        if not build_email_channel(self._settings).enabled:
            raise DomainError(
                "email_not_configured",
                "El correo no está configurado (SMTP_HOST y SMTP_FROM).",
            )
        message = OutboxMessage(
            kind=MessageKind.TEST_EMAIL,
            aggregate_type="user",
            aggregate_id=actor_id,
            available_at=_CLOCK.now(),
            payload={"to": to},
        )
        await SqlOutbox(self._session).enqueue(message)
        await self._audit.record(
            AuditEvent(
                action="test_email_requested",
                actor_user_id=actor_id,
                entity_type="notification",
                entity_id=str(message.id),
                ip=ctx.ip,
                request_id=ctx.request_id,
            )
        )
        await self._session.commit()
        return message.id
