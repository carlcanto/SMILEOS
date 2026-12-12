from typing import Protocol
from uuid import UUID

from app.modules.notifications.domain.messages import OutboxMessage


class Outbox(Protocol):
    """Escribe en la cola dentro de la transacción de quien la usa."""

    async def enqueue(self, message: OutboxMessage) -> None: ...

    async def cancel_pending(self, aggregate_type: str, aggregate_id: UUID) -> int:
        """Cancela los mensajes aún no enviados de esa entidad; devuelve cuántos."""
        ...
