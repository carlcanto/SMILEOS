from datetime import date, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import AwareDatetime

from app.modules.agenda.api.schemas import (
    AppointmentOut,
    AvailabilityOut,
    ChangeStatusRequest,
    CreateAppointmentRequest,
    RescheduleRequest,
    RoomIn,
    RoomOut,
    RoomPatch,
    ScheduleIn,
    ScheduleOut,
    SlotOut,
    UpdateAppointmentRequest,
)
from app.modules.agenda.composition import (
    make_availability,
    make_change_status,
    make_create_appointment,
    make_create_room,
    make_get_appointment,
    make_get_schedule,
    make_list_appointments,
    make_list_rooms,
    make_reschedule,
    make_set_schedule,
    make_update_appointment,
    make_update_room,
)
from app.modules.agenda.domain.entities import AppointmentStatus
from app.modules.identity.api.dependencies import (
    AdminUser,
    ClinicalStaff,
    ContextDep,
    SessionDep,
)

router = APIRouter(prefix="/api/v1/agenda", tags=["agenda"])


# ---------------------------------------------------------------- consultorios


@router.get("/rooms", summary="Listar consultorios")
async def list_rooms(
    _: ClinicalStaff, session: SessionDep, include_inactive: bool = False
) -> list[RoomOut]:
    rooms = await make_list_rooms(session).execute(only_active=not include_inactive)
    return [RoomOut.from_room(r) for r in rooms]


@router.post("/rooms", summary="Crear un consultorio", status_code=201)
async def create_room(
    body: RoomIn, admin: AdminUser, session: SessionDep, ctx: ContextDep
) -> RoomOut:
    room = await make_create_room(session).execute(admin.id, body.name, ctx)
    return RoomOut.from_room(room)


@router.patch("/rooms/{room_id}", summary="Editar un consultorio")
async def update_room(
    room_id: UUID, body: RoomPatch, admin: AdminUser, session: SessionDep, ctx: ContextDep
) -> RoomOut:
    room = await make_update_room(session).execute(
        admin.id, room_id, name=body.name, active=body.active, ctx=ctx
    )
    return RoomOut.from_room(room)


# ---------------------------------------------------------------- horarios


@router.get("/dentists/{dentist_id}/schedule", summary="Consultar el horario de un odontólogo")
async def get_schedule(dentist_id: UUID, _: ClinicalStaff, session: SessionDep) -> ScheduleOut:
    blocks = await make_get_schedule(session).execute(dentist_id)
    return ScheduleOut.build(dentist_id, blocks)


@router.put("/dentists/{dentist_id}/schedule", summary="Guardar el horario de un odontólogo")
async def set_schedule(
    dentist_id: UUID,
    body: ScheduleIn,
    admin: AdminUser,
    session: SessionDep,
    ctx: ContextDep,
) -> ScheduleOut:
    """Reemplaza el horario semanal completo del odontólogo."""
    blocks = await make_set_schedule(session).execute(
        admin.id, dentist_id, [b.to_block() for b in body.blocks], ctx
    )
    return ScheduleOut.build(dentist_id, blocks)


@router.get("/availability", summary="Consultar horarios disponibles")
async def availability(
    request: Request,
    _: ClinicalStaff,
    session: SessionDep,
    dentist_id: UUID,
    day: Annotated[date, Query(alias="date")],
    duration_minutes: Annotated[int, Query(ge=5, le=480, multiple_of=5)] = 30,
) -> AvailabilityOut:
    """Huecos libres del día (en la zona horaria de la clínica) para una cita de esa
    duración, según el horario semanal y las citas activas."""
    timezone: str = request.app.state.settings.clinic_timezone
    slots = await make_availability(session, timezone).execute(
        dentist_id, day, timedelta(minutes=duration_minutes)
    )
    return AvailabilityOut(
        dentist_id=dentist_id,
        date=day,
        duration_minutes=duration_minutes,
        slots=[SlotOut(starts_at=s, ends_at=e) for s, e in slots],
    )


# ---------------------------------------------------------------- citas


@router.get("/appointments", summary="Listar citas")
async def list_appointments(
    _: ClinicalStaff,
    session: SessionDep,
    start: Annotated[AwareDatetime, Query(alias="from")],
    end: Annotated[AwareDatetime, Query(alias="to")],
    dentist_id: UUID | None = None,
    patient_id: UUID | None = None,
    status: Annotated[list[AppointmentStatus] | None, Query()] = None,
) -> list[AppointmentOut]:
    """Citas que se cruzan con el rango [from, to). Máximo dos meses por consulta."""
    views = await make_list_appointments(session).execute(
        start=start, end=end, dentist_id=dentist_id, patient_id=patient_id, statuses=status
    )
    return [AppointmentOut.from_view(v) for v in views]


@router.post("/appointments", summary="Agendar una cita", status_code=201)
async def create_appointment(
    body: CreateAppointmentRequest, user: ClinicalStaff, session: SessionDep, ctx: ContextDep
) -> AppointmentOut:
    view = await make_create_appointment(session).execute(
        user.id, body.to_appointment(user.id), ctx
    )
    return AppointmentOut.from_view(view)


@router.get("/appointments/{appointment_id}", summary="Consultar una cita")
async def get_appointment(
    appointment_id: UUID, _: ClinicalStaff, session: SessionDep
) -> AppointmentOut:
    return AppointmentOut.from_view(await make_get_appointment(session).execute(appointment_id))


@router.patch("/appointments/{appointment_id}", summary="Editar una cita")
async def update_appointment(
    appointment_id: UUID,
    body: UpdateAppointmentRequest,
    user: ClinicalStaff,
    session: SessionDep,
    ctx: ContextDep,
) -> AppointmentOut:
    view = await make_update_appointment(session).execute(
        user.id, appointment_id, body.changes(), ctx
    )
    return AppointmentOut.from_view(view)


@router.post("/appointments/{appointment_id}/status", summary="Cambiar el estado de una cita")
async def change_status(
    appointment_id: UUID,
    body: ChangeStatusRequest,
    user: ClinicalStaff,
    session: SessionDep,
    ctx: ContextDep,
) -> AppointmentOut:
    """Confirmar, marcar atendida o no asistida, o cancelar (con motivo)."""
    view = await make_change_status(session).execute(
        user.id, appointment_id, body.status, body.reason, ctx
    )
    return AppointmentOut.from_view(view)


@router.post(
    "/appointments/{appointment_id}/reschedule", summary="Reprogramar una cita", status_code=201
)
async def reschedule(
    appointment_id: UUID,
    body: RescheduleRequest,
    user: ClinicalStaff,
    session: SessionDep,
    ctx: ContextDep,
) -> AppointmentOut:
    """La cita queda «reprogramada» y se devuelve la cita nueva, enlazada a ella."""
    view = await make_reschedule(session).execute(
        user.id,
        appointment_id,
        starts_at=body.starts_at,
        ends_at=body.ends_at,
        dentist_id=body.dentist_id,
        room_id=body.room_id,
        keep_room="room_id" not in body.model_fields_set,
        reason=body.reason,
        ctx=ctx,
    )
    return AppointmentOut.from_view(view)
