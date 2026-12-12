"""API de notificaciones: alertas en pantalla para el personal y monitoreo de la cola.

Las alertas las ve todo el personal clínico; la cola, el reintento manual y el correo de
prueba son de `admin` [POR CONFIRMAR, D-41].
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from app.modules.identity.api.dependencies import AdminUser, ClinicalStaff, ContextDep, SessionDep
from app.modules.notifications.api.schemas import (
    AlertOut,
    AlertsOut,
    MarkedOut,
    OutboxOut,
    QueuedOut,
    QueueOut,
    TestEmailIn,
)
from app.modules.notifications.composition import Notifications
from app.modules.notifications.domain.messages import OutboxStatus
from app.shared.config import Settings

router = APIRouter(prefix="/api/v1", tags=["notificaciones"])


def get_notifications(request: Request, session: SessionDep) -> Notifications:
    return Notifications(session, request.app.state.settings)


NotificationsDep = Annotated[Notifications, Depends(get_notifications)]


@router.get("/alerts", summary="Listar alertas")
async def list_alerts(
    request: Request,
    _: ClinicalStaff,
    notifications: NotificationsDep,
    unread: bool = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> AlertsOut:
    """Alertas en pantalla, de la más reciente a la más antigua."""
    settings: Settings = request.app.state.settings
    count, alerts = await notifications.alerts(unread_only=unread, limit=limit)
    return AlertsOut(
        unread=count, items=[AlertOut.build(a, settings.clinic_timezone) for a in alerts]
    )


@router.post("/alerts/{alert_id}/read", summary="Marcar una alerta como leída", status_code=204)
async def mark_alert_read(
    alert_id: UUID, user: ClinicalStaff, notifications: NotificationsDep
) -> None:
    await notifications.mark_read(alert_id, user.id)


@router.post("/alerts/read-all", summary="Marcar todas las alertas como leídas")
async def mark_all_read(user: ClinicalStaff, notifications: NotificationsDep) -> MarkedOut:
    return MarkedOut(marked=await notifications.mark_all_read(user.id))


@router.get("/notifications", summary="Listar notificaciones enviadas")
async def list_queue(
    _: AdminUser,
    notifications: NotificationsDep,
    status: OutboxStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> QueueOut:
    """La cola de notificaciones: cuántos mensajes hay en cada estado y los últimos."""
    counts, records = await notifications.queue(status=status, limit=limit)
    return QueueOut(counts=counts, items=[OutboxOut.build(r) for r in records])


@router.post("/notifications/{message_id}/retry", summary="Reintentar una notificación")
async def retry_message(
    message_id: UUID, user: AdminUser, notifications: NotificationsDep, ctx: ContextDep
) -> OutboxOut:
    """Vuelve a poner en cola un mensaje fallido o muerto (intentos a cero)."""
    return OutboxOut.build(await notifications.retry(message_id, user.id, ctx))


@router.post("/notifications/test-email", summary="Enviar un correo de prueba", status_code=202)
async def test_email(
    body: TestEmailIn, user: AdminUser, notifications: NotificationsDep, ctx: ContextDep
) -> QueuedOut:
    """Encola un correo de prueba; el worker lo envía en su próximo ciclo."""
    return QueuedOut(id=await notifications.test_email(body.to, user.id, ctx))
