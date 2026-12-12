"""Registro de lecturas de la ficha clínica (D-06).

Con ``AUDIT_READS=true``, cada endpoint que muestra datos clínicos de un paciente deja una
fila ``record_viewed`` en la bitácora: quién, cuándo, desde qué IP y qué parte de la ficha.
Siempre con ``entity_type="patient"`` y el id del paciente, para poder responder "¿quién vio
la ficha de este paciente?" con un solo filtro. ``details`` lleva solo el nombre de la parte
vista y, si aplica, el id del registro; nunca su contenido.

Se registra después de leer, así una lectura que falla (404, 403) no queda como vista.
"""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.domain.events import AuditEvent
from app.modules.audit.infrastructure.recorder import SqlAuditRecorder
from app.modules.identity.api.dependencies import ContextDep, CurrentUser, SessionDep
from app.modules.identity.domain.entities import User
from app.shared.config import Settings
from app.shared.domain import RequestContext


class ReadAudit:
    def __init__(
        self, *, enabled: bool, session: AsyncSession, user: User, ctx: RequestContext
    ) -> None:
        self._enabled = enabled
        self._session = session
        self._user = user
        self._ctx = ctx

    async def __call__(
        self, patient_id: UUID, resource: str, record_id: UUID | None = None
    ) -> None:
        if not self._enabled:
            return
        details: dict[str, object] = {"resource": resource}
        if record_id is not None:
            details["record_id"] = str(record_id)
        await SqlAuditRecorder(self._session).record(
            AuditEvent(
                action="record_viewed",
                actor_user_id=self._user.id,
                entity_type="patient",
                entity_id=str(patient_id),
                details=details,
                ip=self._ctx.ip,
                request_id=self._ctx.request_id,
            )
        )
        await self._session.commit()


def get_read_audit(
    request: Request, session: SessionDep, user: CurrentUser, ctx: ContextDep
) -> ReadAudit:
    settings: Settings = request.app.state.settings
    return ReadAudit(enabled=settings.audit_reads, session=session, user=user, ctx=ctx)


ReadAuditDep = Annotated[ReadAudit, Depends(get_read_audit)]
