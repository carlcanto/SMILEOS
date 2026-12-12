"""Mensajes de la cola de notificaciones (outbox, ADR-0003)."""

from dataclasses import dataclass, field
from datetime import datetime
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
