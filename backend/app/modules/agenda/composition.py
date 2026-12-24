"""Raíz de composición de la agenda: une los casos de uso con sus adaptadores."""

from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.agenda.application.use_cases import (
    AgendaDeps,
    Availability,
    ChangeAppointmentStatus,
    CreateAppointment,
    CreateRoom,
    GetAppointment,
    GetSchedule,
    ListAppointments,
    ListRooms,
    MarkAttended,
    RescheduleAppointment,
    SetSchedule,
    UpdateAppointment,
    UpdateRoom,
)
from app.modules.agenda.infrastructure.repositories import (
    SqlAppointmentRepository,
    SqlDentistDirectory,
    SqlRoomRepository,
    SqlScheduleRepository,
)
from app.modules.audit.infrastructure.recorder import SqlAuditRecorder
from app.modules.notifications.infrastructure.outbox import SqlOutbox
from app.modules.patients.composition import make_ensure_patient
from app.shared.infrastructure import SqlUnitOfWork, SystemClock
from app.shared.ports import Clock

_CLOCK = SystemClock()


def make_deps(session: AsyncSession, clock: Clock | None = None) -> AgendaDeps:
    return AgendaDeps(
        appointments=SqlAppointmentRepository(session),
        rooms=SqlRoomRepository(session),
        dentists=SqlDentistDirectory(session),
        patients=make_ensure_patient(session),
        outbox=SqlOutbox(session),
        audit=SqlAuditRecorder(session),
        uow=SqlUnitOfWork(session),
        clock=clock or _CLOCK,
    )


def make_create_appointment(session: AsyncSession, clock: Clock | None = None) -> CreateAppointment:
    return CreateAppointment(make_deps(session, clock))


def make_update_appointment(session: AsyncSession) -> UpdateAppointment:
    return UpdateAppointment(make_deps(session))


def make_change_status(session: AsyncSession) -> ChangeAppointmentStatus:
    return ChangeAppointmentStatus(make_deps(session))


def make_reschedule(session: AsyncSession) -> RescheduleAppointment:
    return RescheduleAppointment(make_deps(session))


def make_get_appointment(session: AsyncSession) -> GetAppointment:
    return GetAppointment(SqlAppointmentRepository(session))


def make_list_appointments(session: AsyncSession) -> ListAppointments:
    return ListAppointments(SqlAppointmentRepository(session))


def make_availability(session: AsyncSession, timezone: str) -> Availability:
    return Availability(
        SqlScheduleRepository(session),
        SqlAppointmentRepository(session),
        SqlDentistDirectory(session),
        _CLOCK,
        ZoneInfo(timezone),
    )


def make_create_room(session: AsyncSession) -> CreateRoom:
    return CreateRoom(SqlRoomRepository(session), SqlAuditRecorder(session), SqlUnitOfWork(session))


def make_update_room(session: AsyncSession) -> UpdateRoom:
    return UpdateRoom(SqlRoomRepository(session), SqlAuditRecorder(session), SqlUnitOfWork(session))


def make_list_rooms(session: AsyncSession) -> ListRooms:
    return ListRooms(SqlRoomRepository(session))


def make_get_schedule(session: AsyncSession) -> GetSchedule:
    return GetSchedule(SqlScheduleRepository(session), SqlDentistDirectory(session))


def make_set_schedule(session: AsyncSession) -> SetSchedule:
    return SetSchedule(
        SqlScheduleRepository(session),
        SqlDentistDirectory(session),
        SqlAuditRecorder(session),
        SqlUnitOfWork(session),
    )


def make_mark_attended(session: AsyncSession) -> MarkAttended:
    """Para otros módulos (expediente): marcar la cita atendida sin confirmar."""
    return MarkAttended(make_deps(session))
