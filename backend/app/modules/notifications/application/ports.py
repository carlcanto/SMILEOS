from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from app.modules.notifications.domain.alerts import AlertKind, ReminderView
from app.modules.notifications.domain.messages import OutboxMessage, OutboxStatus, QueuedMessage


class Outbox(Protocol):
    """Escribe en la cola dentro de la transacción de quien la usa."""

    async def enqueue(self, message: OutboxMessage) -> None: ...

    async def cancel_pending(self, aggregate_type: str, aggregate_id: UUID) -> int:
        """Cancela los mensajes aún no enviados de esa entidad; devuelve cuántos."""
        ...


class EmailChannel(Protocol):
    """Canal de correo. Lanza ``DeliveryError`` si no pudo entregar."""

    @property
    def enabled(self) -> bool: ...

    async def send(self, to: str, subject: str, body: str) -> None: ...


class DeliveryUnit(Protocol):
    """Lo que el worker usa para procesar UN mensaje, dentro de una transacción."""

    async def claim_next(self, now: datetime) -> QueuedMessage | None:
        """Toma el siguiente mensaje vencido y lo bloquea (``FOR UPDATE SKIP LOCKED``):
        otro worker no puede tomarlo mientras dure la transacción."""
        ...

    async def reminder(self, appointment_id: UUID) -> ReminderView | None: ...

    async def add_alert(
        self,
        kind: AlertKind,
        *,
        outbox_id: UUID,
        appointment_id: UUID | None,
        now: datetime,
    ) -> None:
        """Crea la alerta en pantalla una sola vez por mensaje (reintentos incluidos)."""
        ...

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
    ) -> None: ...

    async def audit(
        self, action: str, message: QueuedMessage, details: dict[str, object]
    ) -> None: ...

    async def commit(self) -> None: ...


DeliveryUnitFactory = Callable[[], AbstractAsyncContextManager[DeliveryUnit]]
