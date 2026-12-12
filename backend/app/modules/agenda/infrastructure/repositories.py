from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Select, delete, func, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.agenda.application.ports import AppointmentView, PatientBrief
from app.modules.agenda.domain.entities import (
    BLOCKING_STATUSES,
    Appointment,
    AppointmentStatus,
    Room,
    ScheduleBlock,
)
from app.modules.agenda.infrastructure.orm import (
    EXCLUDE_DENTIST,
    EXCLUDE_PATIENT,
    EXCLUDE_ROOM,
    UNIQUE_RESCHEDULE,
    UNIQUE_ROOM_NAME,
    AppointmentRecord,
    DentistScheduleRecord,
    RoomRecord,
)
from app.modules.identity.domain.entities import Role
from app.modules.identity.infrastructure.orm import UserRecord, UserRoleRecord
from app.modules.patients.infrastructure.orm import PatientRecord
from app.shared.domain import RETRYABLE_SQLSTATES, DomainError, RetryableConflict

# Restricción de la base → error de negocio. El mensaje no repite datos de la cita.
_CONSTRAINT_ERRORS = {
    EXCLUDE_DENTIST: ("dentist_busy", "El odontólogo ya tiene una cita en ese horario."),
    EXCLUDE_ROOM: ("room_busy", "El consultorio ya está ocupado en ese horario."),
    EXCLUDE_PATIENT: ("patient_busy", "El paciente ya tiene otra cita en ese horario."),
    UNIQUE_RESCHEDULE: ("already_rescheduled", "Esa cita ya fue reprogramada."),
    UNIQUE_ROOM_NAME: ("room_name_exists", "Ya existe un consultorio con ese nombre."),
}


async def _flush(session: AsyncSession) -> None:
    try:
        await session.flush()
    except IntegrityError as error:
        await session.rollback()
        detail = str(error.orig)
        for constraint, (code, message) in _CONSTRAINT_ERRORS.items():
            if f'"{constraint}"' in detail:
                raise DomainError(code, message) from error
        raise
    except DBAPIError as error:
        if getattr(error.orig, "sqlstate", None) in RETRYABLE_SQLSTATES:
            await session.rollback()
            raise RetryableConflict from error
        raise


class SqlRoomRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    @staticmethod
    def _to_room(record: RoomRecord) -> Room:
        return Room(id=record.id, name=record.name, active=record.active)

    async def get(self, room_id: UUID) -> Room | None:
        record = await self._session.get(RoomRecord, room_id)
        return self._to_room(record) if record else None

    async def add(self, room: Room) -> None:
        self._session.add(RoomRecord(id=room.id, name=room.name, active=room.active))
        await _flush(self._session)

    async def save(self, room: Room) -> None:
        record = await self._session.get(RoomRecord, room.id)
        assert record is not None
        record.name, record.active = room.name, room.active
        await _flush(self._session)

    async def list_all(self, *, only_active: bool) -> list[Room]:
        query = select(RoomRecord).order_by(RoomRecord.name)
        if only_active:
            query = query.where(RoomRecord.active.is_(True))
        rows = await self._session.scalars(query)
        return [self._to_room(r) for r in rows]


class SqlScheduleRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, dentist_id: UUID) -> list[ScheduleBlock]:
        rows = await self._session.scalars(
            select(DentistScheduleRecord)
            .where(DentistScheduleRecord.dentist_id == dentist_id)
            .order_by(DentistScheduleRecord.weekday, DentistScheduleRecord.start_time)
        )
        return [ScheduleBlock(r.weekday, r.start_time, r.end_time) for r in rows]

    async def replace(self, dentist_id: UUID, blocks: list[ScheduleBlock]) -> None:
        await self._session.execute(
            delete(DentistScheduleRecord).where(DentistScheduleRecord.dentist_id == dentist_id)
        )
        self._session.add_all(
            DentistScheduleRecord(
                dentist_id=dentist_id,
                weekday=block.weekday,
                start_time=block.start,
                end_time=block.end,
            )
            for block in blocks
        )
        await self._session.flush()


_APPOINTMENT_FIELDS = (
    "patient_id",
    "dentist_id",
    "room_id",
    "starts_at",
    "ends_at",
    "reasons",
    "other_reason",
    "treatment_type",
    "description",
    "observations",
    "cancel_reason",
    "reschedule_reason",
    "rescheduled_from_id",
    "created_by",
)


def _to_appointment(record: AppointmentRecord) -> Appointment:
    values: dict[str, Any] = {name: getattr(record, name) for name in _APPOINTMENT_FIELDS}
    values["reasons"] = list(record.reasons or [])
    return Appointment(id=record.id, status=AppointmentStatus(record.status), **values)


def _apply(record: AppointmentRecord, appointment: Appointment) -> None:
    for name in _APPOINTMENT_FIELDS:
        setattr(record, name, getattr(appointment, name))
    record.reasons = list(appointment.reasons)
    record.status = appointment.status.value


class SqlAppointmentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, appointment_id: UUID, *, for_update: bool = False) -> Appointment | None:
        query = select(AppointmentRecord).where(AppointmentRecord.id == appointment_id)
        if for_update:
            query = query.with_for_update()
        record = await self._session.scalar(query)
        return _to_appointment(record) if record else None

    async def add(self, appointment: Appointment) -> None:
        record = AppointmentRecord(id=appointment.id)
        _apply(record, appointment)
        self._session.add(record)
        await _flush(self._session)

    async def save(self, appointment: Appointment) -> None:
        record = await self._session.get(AppointmentRecord, appointment.id)
        assert record is not None
        _apply(record, appointment)
        record.updated_at = func.now()
        await _flush(self._session)

    async def busy_periods(
        self, dentist_id: UUID, start: datetime, end: datetime
    ) -> list[tuple[datetime, datetime]]:
        rows = await self._session.execute(
            select(AppointmentRecord.starts_at, AppointmentRecord.ends_at).where(
                AppointmentRecord.dentist_id == dentist_id,
                AppointmentRecord.status.in_([s.value for s in BLOCKING_STATUSES]),
                AppointmentRecord.starts_at < end,
                AppointmentRecord.ends_at > start,
            )
        )
        return [(row.starts_at, row.ends_at) for row in rows]

    def _view_query(self) -> Select[AppointmentRecord, PatientRecord, str, str]:
        return (
            select(
                AppointmentRecord,
                PatientRecord,
                UserRecord.full_name,
                RoomRecord.name,
            )
            .join(PatientRecord, PatientRecord.id == AppointmentRecord.patient_id)
            .join(UserRecord, UserRecord.id == AppointmentRecord.dentist_id)
            .outerjoin(RoomRecord, RoomRecord.id == AppointmentRecord.room_id)
        )

    @staticmethod
    def _to_view(row: Any) -> AppointmentView:
        record, patient, dentist_name, room_name = row
        return AppointmentView(
            appointment=_to_appointment(record),
            patient=PatientBrief(
                id=patient.id,
                full_name=f"{patient.first_name} {patient.last_name}",
                cedula=patient.cedula,
                record_number=patient.record_number,
                phone=patient.phone,
                email=patient.email,
                birth_date=patient.birth_date,
            ),
            dentist_name=dentist_name,
            room_name=room_name,
        )

    async def view(self, appointment_id: UUID) -> AppointmentView | None:
        row = (
            await self._session.execute(
                self._view_query().where(AppointmentRecord.id == appointment_id)
            )
        ).first()
        return self._to_view(row) if row else None

    async def list_views(
        self,
        *,
        start: datetime,
        end: datetime,
        dentist_id: UUID | None,
        patient_id: UUID | None,
        statuses: list[AppointmentStatus] | None,
    ) -> list[AppointmentView]:
        query = self._view_query().where(
            AppointmentRecord.starts_at < end, AppointmentRecord.ends_at > start
        )
        if dentist_id is not None:
            query = query.where(AppointmentRecord.dentist_id == dentist_id)
        if patient_id is not None:
            query = query.where(AppointmentRecord.patient_id == patient_id)
        if statuses:
            query = query.where(AppointmentRecord.status.in_([s.value for s in statuses]))
        query = query.order_by(AppointmentRecord.starts_at, AppointmentRecord.id)
        rows = await self._session.execute(query)
        return [self._to_view(row) for row in rows]


class SqlDentistDirectory:
    """Lee el módulo de identidad: un odontólogo es un usuario activo con ese rol."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def is_active_dentist(self, user_id: UUID) -> bool:
        found = await self._session.scalar(
            select(UserRecord.id)
            .join(UserRoleRecord, UserRoleRecord.user_id == UserRecord.id)
            .where(
                UserRecord.id == user_id,
                UserRecord.is_active.is_(True),
                UserRoleRecord.role_code == Role.ODONTOLOGO.value,
            )
        )
        return found is not None
