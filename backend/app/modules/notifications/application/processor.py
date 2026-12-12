"""Procesamiento de la cola de notificaciones (worker).

Cada mensaje se procesa en su propia transacción: se toma con ``FOR UPDATE SKIP LOCKED``,
se entrega por cada canal y se marca. Si un canal falla de forma transitoria (sin
internet), el mensaje queda ``failed`` y se reintenta con espera creciente; al agotar los
intentos pasa a ``dead`` y aparece una alerta en pantalla. Entrega "al menos una vez": la
alerta en pantalla no se duplica en los reintentos.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from app.modules.notifications.application.ports import (
    DeliveryUnit,
    DeliveryUnitFactory,
    EmailChannel,
)
from app.modules.notifications.domain.alerts import AlertKind, ReminderView
from app.modules.notifications.domain.messages import (
    DeliveryError,
    MessageKind,
    OutboxStatus,
    QueuedMessage,
    RetryPolicy,
)
from app.shared.ports import Clock

logger = logging.getLogger("app.notifications")

ACTIVE_APPOINTMENT = frozenset({"pendiente", "confirmada"})
WEEKDAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MONTHS = [
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
]


@dataclass(frozen=True)
class ClinicInfo:
    name: str
    phone: str | None
    timezone: str


@dataclass
class BatchResult:
    processed: int = 0
    by_status: dict[str, int] = field(default_factory=dict)

    def add(self, status: OutboxStatus) -> None:
        self.processed += 1
        self.by_status[status.value] = self.by_status.get(status.value, 0) + 1


@dataclass
class _Outcome:
    status: OutboxStatus
    result: dict[str, Any]
    error: DeliveryError | None = None
    reason: str | None = None


def reminder_text(view: ReminderView, clinic: ClinicInfo) -> tuple[str, str]:
    local = view.starts_at.astimezone(ZoneInfo(clinic.timezone))
    when = (
        f"el {WEEKDAYS[local.weekday()]} {local.day} de {MONTHS[local.month - 1]} "
        f"a las {local:%H:%M}"
    )
    contact = f" al {clinic.phone}" if clinic.phone else ""
    subject = f"Recordatorio de su cita en {clinic.name}"
    body = (
        f"Hola {view.patient_first_name}:\n\n"
        f"Le recordamos su cita en {clinic.name} {when} con {view.dentist_name}.\n\n"
        f"Si no puede asistir, por favor avísenos{contact}.\n\n"
        f"{clinic.name}\n"
    )
    return subject, body


class OutboxProcessor:
    def __init__(
        self,
        units: DeliveryUnitFactory,
        email: EmailChannel,
        clock: Clock,
        clinic: ClinicInfo,
        policy: RetryPolicy,
    ) -> None:
        self._units = units
        self._email = email
        self._clock = clock
        self._clinic = clinic
        self._policy = policy

    async def run_batch(self, limit: int) -> BatchResult:
        """Procesa hasta ``limit`` mensajes vencidos. Devuelve cuántos y cómo quedaron."""
        batch = BatchResult()
        for _ in range(limit):
            status = await self.process_one()
            if status is None:
                break
            batch.add(status)
        return batch

    async def process_one(self) -> OutboxStatus | None:
        async with self._units() as unit:
            now = self._clock.now()
            message = await unit.claim_next(now)
            if message is None:
                return None
            outcome = await self._deliver(unit, message, now)
            attempts = message.attempts + 1
            status = outcome.status
            available_at: datetime | None = None
            last_error: str | None = outcome.reason
            if outcome.error is not None:
                last_error = outcome.error.code
                if outcome.error.transient and attempts < self._policy.max_attempts:
                    status = OutboxStatus.FAILED
                    available_at = now + self._policy.delay(attempts)
                else:
                    status = OutboxStatus.DEAD
            await unit.finish(
                message.id,
                status=status,
                attempts=attempts,
                available_at=available_at,
                last_error=last_error,
                result=outcome.result,
                now=now,
            )
            await self._record(unit, message, status, attempts, last_error, now)
            await unit.commit()
        logger.info(
            "notification_processed",
            extra={
                "notification_id": str(message.id),
                "kind": message.kind,
                "status": status.value,
                "attempts": attempts,
                "error": last_error,
            },
        )
        return status

    async def _record(
        self,
        unit: DeliveryUnit,
        message: QueuedMessage,
        status: OutboxStatus,
        attempts: int,
        last_error: str | None,
        now: datetime,
    ) -> None:
        if status is OutboxStatus.SENT:
            await unit.audit("notification_sent", message, {"kind": message.kind})
        elif status is OutboxStatus.DEAD:
            appointment_id = _appointment_id(message)
            await unit.add_alert(
                AlertKind.NOTIFICATION_FAILED,
                outbox_id=message.id,
                appointment_id=appointment_id,
                now=now,
            )
            await unit.audit(
                "notification_dead",
                message,
                {"kind": message.kind, "attempts": attempts, "error": last_error},
            )

    async def _deliver(self, unit: DeliveryUnit, message: QueuedMessage, now: datetime) -> _Outcome:
        if message.kind == MessageKind.APPOINTMENT_REMINDER:
            return await self._reminder(unit, message, now)
        if message.kind == MessageKind.TEST_EMAIL:
            return await self._test_email(message)
        return _Outcome(OutboxStatus.DEAD, {}, reason="unknown_kind")

    async def _reminder(
        self, unit: DeliveryUnit, message: QueuedMessage, now: datetime
    ) -> _Outcome:
        appointment_id = _appointment_id(message)
        view = await unit.reminder(appointment_id) if appointment_id else None
        if view is None or view.status not in ACTIVE_APPOINTMENT:
            return _Outcome(OutboxStatus.CANCELLED, {}, reason="appointment_inactive")
        if view.patient_deleted:
            # La ficha se borró y la cita quedó en la agenda: no se le escribe al paciente.
            return _Outcome(OutboxStatus.CANCELLED, {}, reason="patient_deleted")
        if view.starts_at <= now:
            return _Outcome(OutboxStatus.DEAD, {}, reason="expired")
        await unit.add_alert(
            AlertKind.APPOINTMENT_REMINDER,
            outbox_id=message.id,
            appointment_id=view.appointment_id,
            now=now,
        )
        result: dict[str, Any] = {"in_app": "ok"}
        if not view.patient_email:
            result["email"] = "skipped_no_address"
        elif not self._email.enabled:
            result["email"] = "skipped_disabled"
        else:
            subject, body = reminder_text(view, self._clinic)
            try:
                await self._email.send(view.patient_email, subject, body)
            except DeliveryError as error:
                result["email"] = error.code
                return _Outcome(OutboxStatus.SENT, result, error=error)
            result["email"] = "ok"
        return _Outcome(OutboxStatus.SENT, result)

    async def _test_email(self, message: QueuedMessage) -> _Outcome:
        to = str(message.payload.get("to") or "")
        if not self._email.enabled:
            return _Outcome(
                OutboxStatus.DEAD, {"email": "skipped_disabled"}, reason="email_disabled"
            )
        try:
            await self._email.send(
                to,
                f"Prueba de correo de {self._clinic.name}",
                "Este es un correo de prueba de SmileOS. Si lo recibe, el correo funciona.\n",
            )
        except DeliveryError as error:
            return _Outcome(OutboxStatus.SENT, {"email": error.code}, error=error)
        return _Outcome(OutboxStatus.SENT, {"email": "ok"})


def _appointment_id(message: QueuedMessage) -> UUID | None:
    if message.aggregate_type == "appointment":
        return message.aggregate_id
    return None
