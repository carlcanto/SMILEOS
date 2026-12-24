"""Consulta de la bitácora de auditoría (S8). Solo `admin` [POR CONFIRMAR, D-43].

La bitácora ya guarda solo nombres de campos e ids, nunca datos clínicos ni secretos, así
que se devuelve tal cual. Cada consulta queda a su vez registrada (`audit_log_viewed`),
con los nombres de los filtros usados, no sus valores.
"""

import base64
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import AwareDatetime, BaseModel

from app.modules.audit.domain.events import AuditEntry, AuditEvent, AuditFilter
from app.modules.audit.infrastructure.queries import SqlAuditLog
from app.modules.audit.infrastructure.recorder import SqlAuditRecorder
from app.modules.identity.api.dependencies import AdminUser, ContextDep, SessionDep
from app.shared.domain import DomainError

router = APIRouter(prefix="/api/v1", tags=["auditoria"])


class AuditEntryOut(BaseModel):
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

    @classmethod
    def build(cls, entry: AuditEntry) -> "AuditEntryOut":
        return cls(**vars(entry))


class AuditPageOut(BaseModel):
    items: list[AuditEntryOut]
    next_cursor: str | None


def encode_cursor(entry: AuditEntry) -> str:
    raw = f"{entry.occurred_at.isoformat()}|{entry.id}"
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, UUID]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        at, last_id = base64.urlsafe_b64decode(padded.encode()).decode().split("|")
        moment = datetime.fromisoformat(at)
        if moment.tzinfo is None:
            raise ValueError
        return moment, UUID(last_id)
    except ValueError as exc:
        raise DomainError("invalid_cursor", "El cursor de la página no es válido.") from exc


Code = Annotated[str | None, Query(max_length=64, pattern=r"^[a-z0-9_]+$")]


@router.get("/audit-log", summary="Consultar la bitácora de auditoría")
async def list_audit_log(
    user: AdminUser,
    session: SessionDep,
    ctx: ContextDep,
    since: Annotated[AwareDatetime | None, Query(alias="from")] = None,
    until: Annotated[AwareDatetime | None, Query(alias="to")] = None,
    actor_user_id: UUID | None = None,
    action: Code = None,
    entity_type: Code = None,
    entity_id: Annotated[str | None, Query(max_length=64)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
) -> AuditPageOut:
    """Registros de la bitácora, del más reciente al más antiguo. ``from`` incluye y ``to``
    excluye. Para la página siguiente se envía ``cursor`` = ``next_cursor``."""
    if since is not None and until is not None and since >= until:
        raise DomainError("invalid_period", "El final del periodo debe ser posterior al inicio.")
    criteria = AuditFilter(
        since=since,
        until=until,
        actor_user_id=actor_user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
    )
    before = decode_cursor(cursor) if cursor else None
    entries = await SqlAuditLog(session).find(criteria, limit=limit + 1, before=before)
    page = entries[:limit]
    await SqlAuditRecorder(session).record(
        AuditEvent(
            action="audit_log_viewed",
            actor_user_id=user.id,
            details={"filters": criteria.used(), "page": before is not None},
            ip=ctx.ip,
            request_id=ctx.request_id,
        )
    )
    await session.commit()
    return AuditPageOut(
        items=[AuditEntryOut.build(e) for e in page],
        next_cursor=encode_cursor(page[-1]) if len(entries) > limit else None,
    )
