"""Casos de uso de pacientes.

Cada escritura registra su evento de auditoría en la misma transacción. La auditoría
guarda qué campos cambiaron, nunca sus valores: son datos personales o clínicos.
"""

from dataclasses import dataclass, replace
from datetime import date
from typing import Any
from uuid import UUID, uuid4

from app.modules.audit.application.ports import AuditRecorder
from app.modules.audit.domain.events import AuditEvent
from app.modules.patients.application.ports import (
    ConsentRepository,
    MedicalHistoryRepository,
    PatientRepository,
)
from app.modules.patients.domain.entities import (
    EDITABLE_FIELDS,
    HISTORY_FIELDS,
    Consent,
    ConsentType,
    MedicalHistory,
    Patient,
    PatientStatus,
)
from app.shared.clinic_time import clinic_date
from app.shared.domain import DomainError, RequestContext
from app.shared.fields import required_field
from app.shared.ports import Clock, UnitOfWork

PATIENT_NOT_FOUND = "No existe un paciente con ese identificador."


def patient_not_found() -> DomainError:
    return DomainError("patient_not_found", PATIENT_NOT_FOUND)


def _event(
    action: str,
    actor_id: UUID | None,
    patient_id: UUID,
    ctx: RequestContext,
    details: dict[str, object] | None = None,
) -> AuditEvent:
    return AuditEvent(
        action=action,
        actor_user_id=actor_id,
        entity_type="patient",
        entity_id=str(patient_id),
        details=details or {},
        ip=ctx.ip,
        request_id=ctx.request_id,
    )


def _validate_birth_date(birth_date: date, today: date) -> None:
    if birth_date > today:
        raise DomainError("invalid_birth_date", "La fecha de nacimiento no puede ser futura.")


@dataclass(frozen=True)
class ConsentInput:
    consent_type: ConsentType
    accepted: bool
    accepted_on: date | None = None
    notes: str | None = None


@dataclass(frozen=True)
class PatientDetail:
    patient: Patient
    history: MedicalHistory | None
    consents: list[Consent]


def current_consents(consents: list[Consent]) -> dict[ConsentType, Consent]:
    """El registro más reciente de cada tipo (la lista viene del más reciente al más antiguo)."""
    current: dict[ConsentType, Consent] = {}
    for consent in consents:
        current.setdefault(consent.consent_type, consent)
    return current


class _Base:
    def __init__(
        self,
        patients: PatientRepository,
        histories: MedicalHistoryRepository,
        consents: ConsentRepository,
        audit: AuditRecorder,
        uow: UnitOfWork,
        clock: Clock,
    ) -> None:
        self._patients = patients
        self._histories = histories
        self._consents = consents
        self._audit = audit
        self._uow = uow
        self._clock = clock

    async def _get_live(self, patient_id: UUID) -> Patient:
        patient = await self._patients.get(patient_id)
        if patient is None:
            raise patient_not_found()
        return patient

    async def _record_consents(
        self, actor_id: UUID, patient: Patient, items: list[ConsentInput]
    ) -> list[Consent]:
        now = self._clock.now()
        saved: list[Consent] = []
        for item in items:
            today = clinic_date(now)
            accepted_on = item.accepted_on or today
            if accepted_on > today:
                raise DomainError(
                    "invalid_consent_date", "La fecha del consentimiento no puede ser futura."
                )
            consent = Consent(
                id=uuid4(),
                patient_id=patient.id,
                consent_type=item.consent_type,
                accepted=item.accepted,
                accepted_on=accepted_on,
                recorded_by=actor_id,
                recorded_at=now,
                notes=item.notes,
            )
            await self._consents.add(consent)
            saved.append(consent)
        return saved


class RegisterPatient(_Base):
    """Alta de una ficha completa: datos, antecedentes y consentimientos en una transacción.

    El formulario del frontend es un asistente de varias pestañas que se guarda de una vez;
    si algo falla no queda una ficha a medias.
    """

    async def execute(
        self,
        actor_id: UUID,
        *,
        data: dict[str, Any],
        history: dict[str, Any] | None,
        consents: list[ConsentInput],
        ctx: RequestContext,
    ) -> PatientDetail:
        now = self._clock.now()
        _validate_birth_date(data["birth_date"], clinic_date(now))
        patient = Patient(id=uuid4(), created_at=now, registered_by=actor_id, **data)
        await self._patients.add(patient)
        saved_history: MedicalHistory | None = None
        if history is not None:
            saved_history = MedicalHistory(
                patient_id=patient.id, updated_at=now, updated_by=actor_id, **history
            )
            await self._histories.upsert(saved_history)
        saved_consents = await self._record_consents(actor_id, patient, consents)
        await self._audit.record(
            _event(
                "patient_created",
                actor_id,
                patient.id,
                ctx,
                {
                    "with_history": saved_history is not None,
                    "consents": sorted(c.consent_type.value for c in saved_consents),
                },
            )
        )
        await self._uow.commit()
        return PatientDetail(patient, saved_history, list(reversed(saved_consents)))


class GetPatient(_Base):
    async def execute(self, patient_id: UUID, *, include_deleted: bool = False) -> PatientDetail:
        patient = await self._patients.get(patient_id, include_deleted=include_deleted)
        if patient is None:
            raise patient_not_found()
        history = await self._histories.get(patient.id)
        consents = await self._consents.list_for_patient(patient.id)
        return PatientDetail(patient, history, consents)


class SearchPatients:
    def __init__(self, patients: PatientRepository) -> None:
        self._patients = patients

    async def execute(
        self,
        *,
        query: str | None,
        status: PatientStatus | None,
        include_deleted: bool,
        page: int,
        per_page: int,
    ) -> tuple[list[Patient], int]:
        return await self._patients.search(
            query=query,
            status=status,
            include_deleted=include_deleted,
            page=page,
            per_page=per_page,
        )


class UpdatePatient(_Base):
    async def execute(
        self, actor_id: UUID, patient_id: UUID, *, changes: dict[str, Any], ctx: RequestContext
    ) -> Patient:
        patient = await self._get_live(patient_id)
        changed = [
            name
            for name, value in changes.items()
            if name in EDITABLE_FIELDS and getattr(patient, name) != value
        ]
        if not changed:
            return patient
        updated = replace(patient, **{name: changes[name] for name in changed})
        if "birth_date" in changed:
            _validate_birth_date(updated.birth_date, clinic_date(self._clock.now()))
        for name in ("cedula", "first_name", "last_name", "birth_date"):
            if getattr(updated, name) in (None, ""):
                raise required_field(name)
        updated.updated_at = self._clock.now()
        await self._patients.save(updated)
        await self._audit.record(
            _event("patient_updated", actor_id, patient.id, ctx, {"changed": sorted(changed)})
        )
        await self._uow.commit()
        return updated


class DeletePatient(_Base):
    """Borrado lógico: la ficha se oculta pero se conserva (expediente clínico)."""

    async def execute(self, actor_id: UUID, patient_id: UUID, *, ctx: RequestContext) -> None:
        patient = await self._get_live(patient_id)
        patient.deleted_at = self._clock.now()
        patient.deleted_by = actor_id
        await self._patients.save(patient)
        await self._audit.record(_event("patient_deleted", actor_id, patient.id, ctx))
        await self._uow.commit()


class RestorePatient(_Base):
    async def execute(self, actor_id: UUID, patient_id: UUID, *, ctx: RequestContext) -> Patient:
        patient = await self._patients.get(patient_id, include_deleted=True)
        if patient is None:
            raise patient_not_found()
        if not patient.is_deleted:
            return patient
        patient.deleted_at = None
        patient.deleted_by = None
        # Si mientras tanto se registró otra ficha con la misma cédula, la base lo rechaza.
        await self._patients.save(patient)
        await self._audit.record(_event("patient_restored", actor_id, patient.id, ctx))
        await self._uow.commit()
        return patient


class UpdateMedicalHistory(_Base):
    async def execute(
        self, actor_id: UUID, patient_id: UUID, *, changes: dict[str, Any], ctx: RequestContext
    ) -> MedicalHistory:
        patient = await self._get_live(patient_id)
        history = await self._histories.get(patient.id) or MedicalHistory(patient_id=patient.id)
        changed = [
            name
            for name, value in changes.items()
            if name in HISTORY_FIELDS and getattr(history, name) != value
        ]
        if not changed:
            return history
        updated = replace(history, **{name: changes[name] for name in changed})
        updated.updated_at = self._clock.now()
        updated.updated_by = actor_id
        await self._histories.upsert(updated)
        await self._audit.record(
            _event(
                "patient_history_updated", actor_id, patient.id, ctx, {"changed": sorted(changed)}
            )
        )
        await self._uow.commit()
        return updated


class RecordConsents(_Base):
    async def execute(
        self, actor_id: UUID, patient_id: UUID, *, items: list[ConsentInput], ctx: RequestContext
    ) -> list[Consent]:
        patient = await self._get_live(patient_id)
        saved = await self._record_consents(actor_id, patient, items)
        await self._audit.record(
            _event(
                "patient_consent_recorded",
                actor_id,
                patient.id,
                ctx,
                {
                    "consents": [
                        {"type": c.consent_type.value, "accepted": c.accepted} for c in saved
                    ]
                },
            )
        )
        await self._uow.commit()
        return saved


class EnsurePatientExists:
    """Consulta para otros módulos (agenda, expediente, finanzas): el paciente existe y no
    está borrado. Es la única puerta de entrada al módulo de pacientes desde fuera."""

    def __init__(self, patients: PatientRepository) -> None:
        self._patients = patients

    async def execute(self, patient_id: UUID) -> Patient:
        patient = await self._patients.get(patient_id)
        if patient is None:
            raise patient_not_found()
        return patient
