"""Casos de uso de la agenda.

La base de datos es la que garantiza que un odontólogo, un consultorio o un paciente no
tengan dos citas a la vez (restricciones de exclusión): comprobarlo antes en el código
dejaría pasar dos peticiones simultáneas. Cada cita activa deja su recordatorio en la
cola de notificaciones dentro de la misma transacción.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta, tzinfo
from typing import Any
from uuid import UUID, uuid4

from app.modules.agenda.application.ports import (
    AppointmentRepository,
    AppointmentView,
    DentistDirectory,
    PatientChecker,
    RoomRepository,
    ScheduleRepository,
)
from app.modules.agenda.domain.entities import (
    EDITABLE_FIELDS,
    TIME_FIELDS,
    TRANSITIONS,
    Appointment,
    AppointmentStatus,
    Room,
    ScheduleBlock,
    free_slots,
    validate_period,
    validate_reasons,
    validate_schedule,
)
from app.modules.audit.application.ports import AuditRecorder
from app.modules.audit.domain.events import AuditEvent
from app.modules.notifications.application.ports import Outbox
from app.modules.notifications.domain.messages import MessageKind, OutboxMessage
from app.shared.domain import DomainError, RequestContext, RetryableConflict
from app.shared.ports import Clock, UnitOfWork

# Cuánto antes de la cita sale el recordatorio [POR CONFIRMAR con la clínica].
REMINDER_LEAD = timedelta(hours=24)
# Rango máximo de una consulta de la agenda (dos meses).
MAX_LIST_RANGE = timedelta(days=62)
AGGREGATE = "appointment"
# Intentos ante un bloqueo mutuo entre transacciones (ver RetryableConflict).
MAX_ATTEMPTS = 3


def appointment_not_found() -> DomainError:
    return DomainError("appointment_not_found", "No existe una cita con ese identificador.")


def room_not_found() -> DomainError:
    return DomainError("room_not_found", "No existe un consultorio con ese identificador.")


def _event(
    action: str,
    actor_id: UUID | None,
    entity_type: str,
    entity_id: UUID,
    ctx: RequestContext,
    details: dict[str, object] | None = None,
) -> AuditEvent:
    return AuditEvent(
        action=action,
        actor_user_id=actor_id,
        entity_type=entity_type,
        entity_id=str(entity_id),
        details=details or {},
        ip=ctx.ip,
        request_id=ctx.request_id,
    )


# ---------------------------------------------------------------- consultorios


class CreateRoom:
    def __init__(self, rooms: RoomRepository, audit: AuditRecorder, uow: UnitOfWork) -> None:
        self._rooms, self._audit, self._uow = rooms, audit, uow

    async def execute(self, actor_id: UUID, name: str, ctx: RequestContext) -> Room:
        room = Room(name=name)
        await self._rooms.add(room)
        await self._audit.record(_event("room_created", actor_id, "room", room.id, ctx))
        await self._uow.commit()
        return room


class UpdateRoom:
    def __init__(self, rooms: RoomRepository, audit: AuditRecorder, uow: UnitOfWork) -> None:
        self._rooms, self._audit, self._uow = rooms, audit, uow

    async def execute(
        self,
        actor_id: UUID,
        room_id: UUID,
        *,
        name: str | None,
        active: bool | None,
        ctx: RequestContext,
    ) -> Room:
        room = await self._rooms.get(room_id)
        if room is None:
            raise room_not_found()
        changed = []
        if name is not None and name != room.name:
            room.name = name
            changed.append("name")
        if active is not None and active != room.active:
            room.active = active
            changed.append("active")
        if changed:
            await self._rooms.save(room)
            await self._audit.record(
                _event("room_updated", actor_id, "room", room.id, ctx, {"fields": changed})
            )
            await self._uow.commit()
        return room


class ListRooms:
    def __init__(self, rooms: RoomRepository) -> None:
        self._rooms = rooms

    async def execute(self, *, only_active: bool) -> list[Room]:
        return await self._rooms.list_all(only_active=only_active)


# ---------------------------------------------------------------- horarios


class GetSchedule:
    def __init__(self, schedules: ScheduleRepository, dentists: DentistDirectory) -> None:
        self._schedules, self._dentists = schedules, dentists

    async def execute(self, dentist_id: UUID) -> list[ScheduleBlock]:
        if not await self._dentists.is_active_dentist(dentist_id):
            raise _dentist_not_found()
        return await self._schedules.get(dentist_id)


class SetSchedule:
    """Reemplaza el horario semanal completo del odontólogo."""

    def __init__(
        self,
        schedules: ScheduleRepository,
        dentists: DentistDirectory,
        audit: AuditRecorder,
        uow: UnitOfWork,
    ) -> None:
        self._schedules, self._dentists = schedules, dentists
        self._audit, self._uow = audit, uow

    async def execute(
        self,
        actor_id: UUID,
        dentist_id: UUID,
        blocks: list[ScheduleBlock],
        ctx: RequestContext,
    ) -> list[ScheduleBlock]:
        if not await self._dentists.is_active_dentist(dentist_id):
            raise _dentist_not_found()
        validate_schedule(blocks)
        ordered = sorted(blocks, key=lambda b: (b.weekday, b.start))
        await self._schedules.replace(dentist_id, ordered)
        await self._audit.record(
            _event(
                "dentist_schedule_set",
                actor_id,
                "user",
                dentist_id,
                ctx,
                {"blocks": len(ordered)},
            )
        )
        await self._uow.commit()
        return ordered


def _dentist_not_found() -> DomainError:
    return DomainError("dentist_not_found", "No existe un odontólogo activo con ese identificador.")


# ---------------------------------------------------------------- citas


@dataclass(frozen=True)
class AgendaDeps:
    appointments: AppointmentRepository
    rooms: RoomRepository
    dentists: DentistDirectory
    patients: PatientChecker
    outbox: Outbox
    audit: AuditRecorder
    uow: UnitOfWork
    clock: Clock


class _AppointmentCommand:
    def __init__(self, deps: AgendaDeps) -> None:
        self._d = deps

    async def _retrying(self, run: Callable[[], Awaitable[AppointmentView]]) -> AppointmentView:
        """Dos citas simultáneas en el mismo horario pueden bloquearse entre sí: la base
        aborta una de ellas. Se repite, y en el segundo intento la base ya informa el
        solape real (``dentist_busy``, ``room_busy``…)."""
        for _ in range(MAX_ATTEMPTS - 1):
            try:
                return await run()
            except RetryableConflict:
                continue
        try:
            return await run()
        except RetryableConflict as error:
            raise DomainError(
                "concurrent_conflict", "Otra persona modificó la agenda a la vez. Intente de nuevo."
            ) from error

    async def _load_for_update(self, appointment_id: UUID) -> Appointment:
        appointment = await self._d.appointments.get(appointment_id, for_update=True)
        if appointment is None:
            raise appointment_not_found()
        return appointment

    async def _check_resources(self, appointment: Appointment) -> None:
        if not await self._d.dentists.is_active_dentist(appointment.dentist_id):
            raise _dentist_not_found()
        if appointment.room_id is not None:
            room = await self._d.rooms.get(appointment.room_id)
            if room is None or not room.active:
                raise room_not_found()

    def _check_future(self, appointment: Appointment) -> None:
        if appointment.starts_at < self._d.clock.now():
            raise DomainError("appointment_in_past", "No se puede agendar en una hora pasada.")

    async def _enqueue_reminder(self, appointment: Appointment) -> None:
        now = self._d.clock.now()
        await self._d.outbox.enqueue(
            OutboxMessage(
                kind=MessageKind.APPOINTMENT_REMINDER,
                aggregate_type=AGGREGATE,
                aggregate_id=appointment.id,
                available_at=max(now, appointment.starts_at - REMINDER_LEAD),
                payload={"appointment_id": str(appointment.id)},
            )
        )

    async def _view(self, appointment_id: UUID) -> AppointmentView:
        view = await self._d.appointments.view(appointment_id)
        if view is None:  # pragma: no cover - se acaba de escribir en la misma transacción
            raise appointment_not_found()
        return view


class CreateAppointment(_AppointmentCommand):
    async def execute(
        self, actor_id: UUID, appointment: Appointment, ctx: RequestContext
    ) -> AppointmentView:
        return await self._retrying(lambda: self._run(actor_id, appointment, ctx))

    async def _run(
        self, actor_id: UUID, appointment: Appointment, ctx: RequestContext
    ) -> AppointmentView:
        if not appointment.is_blocking:
            raise DomainError(
                "invalid_status", "Una cita nueva solo puede quedar pendiente o confirmada."
            )
        validate_period(appointment.starts_at, appointment.ends_at)
        validate_reasons(appointment.reasons, appointment.other_reason)
        self._check_future(appointment)
        await self._d.patients.execute(appointment.patient_id)
        await self._check_resources(appointment)
        await self._d.appointments.add(appointment)
        await self._enqueue_reminder(appointment)
        await self._d.audit.record(
            _event(
                "appointment_created",
                actor_id,
                AGGREGATE,
                appointment.id,
                ctx,
                {"status": appointment.status.value},
            )
        )
        view = await self._view(appointment.id)
        await self._d.uow.commit()
        return view


class UpdateAppointment(_AppointmentCommand):
    """Edita una cita activa. Si cambia la hora, el odontólogo o el consultorio, se
    revisa de nuevo el solape y se rehace el recordatorio."""

    async def execute(
        self,
        actor_id: UUID,
        appointment_id: UUID,
        changes: dict[str, Any],
        ctx: RequestContext,
    ) -> AppointmentView:
        return await self._retrying(lambda: self._run(actor_id, appointment_id, changes, ctx))

    async def _run(
        self,
        actor_id: UUID,
        appointment_id: UUID,
        changes: dict[str, Any],
        ctx: RequestContext,
    ) -> AppointmentView:
        unknown = set(changes) - set(EDITABLE_FIELDS)
        if unknown:  # pragma: no cover - el esquema de la API ya lo impide
            raise DomainError("validation_error", "Hay campos que no se pueden editar.")
        current = await self._load_for_update(appointment_id)
        if not current.is_blocking:
            raise DomainError(
                "appointment_closed", "Solo se editan citas pendientes o confirmadas."
            )
        changed = [name for name, value in changes.items() if getattr(current, name) != value]
        if not changed:
            return await self._view(appointment_id)
        updated = replace(current, **{name: changes[name] for name in changed})
        validate_period(updated.starts_at, updated.ends_at)
        validate_reasons(updated.reasons, updated.other_reason)
        moved = bool(TIME_FIELDS & set(changed))
        if moved:
            self._check_future(updated)
            await self._check_resources(updated)
        await self._d.appointments.save(updated)
        if moved:
            await self._d.outbox.cancel_pending(AGGREGATE, updated.id)
            await self._enqueue_reminder(updated)
        await self._d.audit.record(
            _event(
                "appointment_updated",
                actor_id,
                AGGREGATE,
                updated.id,
                ctx,
                {"fields": sorted(changed)},
            )
        )
        view = await self._view(updated.id)
        await self._d.uow.commit()
        return view


class ChangeAppointmentStatus(_AppointmentCommand):
    async def execute(
        self,
        actor_id: UUID,
        appointment_id: UUID,
        target: AppointmentStatus,
        reason: str | None,
        ctx: RequestContext,
    ) -> AppointmentView:
        return await self._retrying(
            lambda: self._run(actor_id, appointment_id, target, reason, ctx)
        )

    async def _run(
        self,
        actor_id: UUID,
        appointment_id: UUID,
        target: AppointmentStatus,
        reason: str | None,
        ctx: RequestContext,
    ) -> AppointmentView:
        current = await self._load_for_update(appointment_id)
        if target not in TRANSITIONS.get(current.status, frozenset()):
            raise DomainError(
                "invalid_transition", "La cita no puede pasar a ese estado desde el actual."
            )
        if target is AppointmentStatus.CANCELADA and not reason:
            raise DomainError("required_field", "Indique el motivo de la cancelación.")
        if target in (AppointmentStatus.ATENDIDA, AppointmentStatus.NO_ASISTIO) and (
            current.starts_at > self._d.clock.now()
        ):
            raise DomainError(
                "appointment_not_started",
                "Solo se marca como atendida o no asistida una cita que ya empezó.",
            )
        updated = replace(
            current,
            status=target,
            cancel_reason=reason if target is AppointmentStatus.CANCELADA else None,
        )
        await self._d.appointments.save(updated)
        if not updated.is_blocking:
            await self._d.outbox.cancel_pending(AGGREGATE, updated.id)
        await self._d.audit.record(
            _event(
                "appointment_status_changed",
                actor_id,
                AGGREGATE,
                updated.id,
                ctx,
                {"from": current.status.value, "to": target.value},
            )
        )
        view = await self._view(updated.id)
        await self._d.uow.commit()
        return view


class RescheduleAppointment(_AppointmentCommand):
    """La cita original queda como «reprogramada» y se crea una nueva enlazada a ella,
    así queda la historia de cada cambio."""

    async def execute(
        self,
        actor_id: UUID,
        appointment_id: UUID,
        *,
        starts_at: datetime,
        ends_at: datetime,
        dentist_id: UUID | None,
        room_id: UUID | None,
        keep_room: bool,
        reason: str,
        ctx: RequestContext,
    ) -> AppointmentView:
        return await self._retrying(
            lambda: self._run(
                actor_id,
                appointment_id,
                starts_at=starts_at,
                ends_at=ends_at,
                dentist_id=dentist_id,
                room_id=room_id,
                keep_room=keep_room,
                reason=reason,
                ctx=ctx,
            )
        )

    async def _run(
        self,
        actor_id: UUID,
        appointment_id: UUID,
        *,
        starts_at: datetime,
        ends_at: datetime,
        dentist_id: UUID | None,
        room_id: UUID | None,
        keep_room: bool,
        reason: str,
        ctx: RequestContext,
    ) -> AppointmentView:
        original = await self._load_for_update(appointment_id)
        if not original.is_blocking:
            raise DomainError(
                "appointment_closed", "Solo se reprograman citas pendientes o confirmadas."
            )
        new = replace(
            original,
            id=uuid4(),
            starts_at=starts_at,
            ends_at=ends_at,
            dentist_id=dentist_id or original.dentist_id,
            room_id=original.room_id if keep_room else room_id,
            status=AppointmentStatus.CONFIRMADA,
            cancel_reason=None,
            reschedule_reason=reason,
            rescheduled_from_id=original.id,
            created_by=actor_id,
        )
        validate_period(new.starts_at, new.ends_at)
        self._check_future(new)
        await self._check_resources(new)
        # Primero se libera el horario original; luego la base valida la cita nueva.
        await self._d.appointments.save(replace(original, status=AppointmentStatus.REPROGRAMADA))
        await self._d.outbox.cancel_pending(AGGREGATE, original.id)
        await self._d.appointments.add(new)
        await self._enqueue_reminder(new)
        await self._d.audit.record(
            _event(
                "appointment_rescheduled",
                actor_id,
                AGGREGATE,
                original.id,
                ctx,
                {"new_appointment_id": str(new.id)},
            )
        )
        view = await self._view(new.id)
        await self._d.uow.commit()
        return view


class GetAppointment:
    def __init__(self, appointments: AppointmentRepository) -> None:
        self._appointments = appointments

    async def execute(self, appointment_id: UUID) -> AppointmentView:
        view = await self._appointments.view(appointment_id)
        if view is None:
            raise appointment_not_found()
        return view


class ListAppointments:
    def __init__(self, appointments: AppointmentRepository) -> None:
        self._appointments = appointments

    async def execute(
        self,
        *,
        start: datetime,
        end: datetime,
        dentist_id: UUID | None = None,
        patient_id: UUID | None = None,
        statuses: list[AppointmentStatus] | None = None,
    ) -> list[AppointmentView]:
        if end <= start:
            raise DomainError(
                "invalid_period", "El final del periodo debe ser posterior al inicio."
            )
        if end - start > MAX_LIST_RANGE:
            raise DomainError("invalid_period", "Consulte como máximo dos meses a la vez.")
        return await self._appointments.list_views(
            start=start,
            end=end,
            dentist_id=dentist_id,
            patient_id=patient_id,
            statuses=statuses,
        )


class Availability:
    """Huecos libres de un odontólogo en un día, según su horario y sus citas activas."""

    def __init__(
        self,
        schedules: ScheduleRepository,
        appointments: AppointmentRepository,
        dentists: DentistDirectory,
        clock: Clock,
        zone: tzinfo,
    ) -> None:
        self._schedules, self._appointments = schedules, appointments
        self._dentists, self._clock, self._zone = dentists, clock, zone

    async def execute(
        self, dentist_id: UUID, day: date, duration: timedelta
    ) -> list[tuple[datetime, datetime]]:
        if not await self._dentists.is_active_dentist(dentist_id):
            raise _dentist_not_found()
        blocks = await self._schedules.get(dentist_id)
        day_start = datetime.combine(day, time.min, tzinfo=self._zone)
        busy = await self._appointments.busy_periods(
            dentist_id, day_start, day_start + timedelta(days=1)
        )
        return free_slots(day, self._zone, blocks, busy, duration, self._clock.now())


class MarkAttended:
    """Para el expediente: al firmar la evolución de una cita, la cita queda atendida.

    No confirma la transacción: la confirma quien la llama, junto con la evolución. Acepta
    una cita confirmada que ya empezó, o una ya atendida (la evolución se escribe después).
    """

    def __init__(self, deps: AgendaDeps) -> None:
        self._d = deps

    async def execute(
        self, actor_id: UUID, appointment_id: UUID, patient_id: UUID, ctx: RequestContext
    ) -> None:
        current = await self._d.appointments.get(appointment_id, for_update=True)
        if current is None:
            raise appointment_not_found()
        if current.patient_id != patient_id:
            raise DomainError(
                "appointment_patient_mismatch", "La cita no corresponde a ese paciente."
            )
        if current.status is AppointmentStatus.ATENDIDA:
            return
        if current.status is not AppointmentStatus.CONFIRMADA:
            raise DomainError("invalid_transition", "Solo se atiende una cita confirmada.")
        if current.starts_at > self._d.clock.now():
            raise DomainError(
                "appointment_not_started",
                "Solo se marca como atendida una cita que ya empezó.",
            )
        await self._d.appointments.save(replace(current, status=AppointmentStatus.ATENDIDA))
        await self._d.outbox.cancel_pending(AGGREGATE, current.id)
        await self._d.audit.record(
            _event(
                "appointment_status_changed",
                actor_id,
                AGGREGATE,
                current.id,
                ctx,
                {"from": current.status.value, "to": AppointmentStatus.ATENDIDA.value},
            )
        )
