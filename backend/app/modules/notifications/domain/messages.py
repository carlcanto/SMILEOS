"""Mensajes de la cola de notificaciones (outbox, ADR-0003 y ADR-0012)."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4


class OutboxStatus(StrEnum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    DEAD = "dead"
    # La acción que originó el mensaje se deshizo (por ejemplo, la cita se canceló).
    CANCELLED = "cancelled"


class MessageKind(StrEnum):
    APPOINTMENT_REMINDER = "appointment_reminder"
    # Correo de prueba que pide un administrador para comprobar el SMTP.
    TEST_EMAIL = "test_email"


@dataclass(frozen=True)
class OutboxMessage:
    """Un aviso por enviar.

    ``payload`` guarda solo identificadores: el texto se arma al enviar, con los datos
    vigentes, para no copiar datos personales a la cola.
    """

    kind: MessageKind
    aggregate_type: str
    aggregate_id: UUID
    available_at: datetime
    payload: dict[str, Any] = field(default_factory=dict)
    id: UUID = field(default_factory=uuid4)


@dataclass(frozen=True)
class QueuedMessage:
    """Un mensaje tomado de la cola por el worker."""

    id: UUID
    kind: str
    aggregate_type: str
    aggregate_id: UUID
    payload: dict[str, Any]
    attempts: int


class DeliveryError(Exception):
    """Un canal no pudo entregar. ``transient``: vale la pena reintentar (sin internet,
    servidor caído); si no, el mensaje no saldrá nunca (dirección rechazada)."""

    def __init__(self, code: str, *, transient: bool) -> None:
        super().__init__(code)
        self.code = code
        self.transient = transient


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 20
    base: timedelta = timedelta(seconds=30)
    cap: timedelta = timedelta(minutes=30)

    def delay(self, attempts: int) -> timedelta:
        """Espera creciente: base, 2·base, 4·base… hasta ``cap``. ``attempts`` cuenta el
        intento que acaba de fallar (1 para el primero)."""
        exponent = min(max(attempts - 1, 0), 30)
        delay: timedelta = self.base * (2**exponent)
        return min(delay, self.cap)
