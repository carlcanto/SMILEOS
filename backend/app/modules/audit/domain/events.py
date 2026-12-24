from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID


@dataclass(frozen=True)
class AuditEvent:
    """Una acción que debe quedar registrada: quién, qué, sobre qué y desde dónde.

    ``details`` nunca debe contener contraseñas, tokens ni datos clínicos.
    """

    action: str
    actor_user_id: UUID | None = None
    entity_type: str | None = None
    entity_id: str | None = None
    details: dict[str, object] = field(default_factory=dict)
    ip: str | None = None
    request_id: str | None = None


@dataclass(frozen=True)
class AuditEntry:
    """Un registro de la bitácora tal como se consulta, con el nombre de quien actuó."""

    id: UUID
    occurred_at: datetime
    actor_user_id: UUID | None
    actor_name: str | None
    action: str
    entity_type: str | None
    entity_id: str | None
    details: dict[str, Any]
    ip: str | None
    request_id: str | None


@dataclass(frozen=True)
class AuditFilter:
    since: datetime | None = None
    until: datetime | None = None
    actor_user_id: UUID | None = None
    action: str | None = None
    entity_type: str | None = None
    entity_id: str | None = None

    def used(self) -> list[str]:
        """Nombres de los filtros usados (para auditar la consulta sin sus valores)."""
        return [name for name, value in vars(self).items() if value is not None]
