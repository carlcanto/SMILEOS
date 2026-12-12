from dataclasses import fields
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.modules.patients.domain.entities import (
    COMPACT_PATTERN,
    HISTORY_FIELDS,
    Consent,
    ConsentType,
    MaritalStatus,
    MedicalCondition,
    MedicalHistory,
    Patient,
    PatientStatus,
    PatientType,
    Sex,
    compact_search_term,
    normalize_search_text,
)
from app.modules.patients.infrastructure.orm import (
    ConsentRecord,
    MedicalHistoryRecord,
    PatientRecord,
)
from app.shared.domain import DomainError

_ENUM_FIELDS = {
    "sex": Sex,
    "marital_status": MaritalStatus,
    "status": PatientStatus,
    "patient_type": PatientType,
}
_PATIENT_COLUMNS = [f.name for f in fields(Patient) if f.name not in ("record_number",)]


def _to_patient(record: PatientRecord) -> Patient:
    values = {name: getattr(record, name) for name in _PATIENT_COLUMNS}
    for name, enum in _ENUM_FIELDS.items():
        if values[name] is not None:
            values[name] = enum(values[name])
    return Patient(record_number=record.record_number, **values)


def _apply(record: PatientRecord, patient: Patient) -> None:
    for name in _PATIENT_COLUMNS:
        value = getattr(patient, name)
        setattr(record, name, value.value if name in _ENUM_FIELDS and value else value)
    record.search_text = patient.search_text


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class SqlPatientRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, patient_id: UUID, *, include_deleted: bool = False) -> Patient | None:
        record = await self._session.get(PatientRecord, patient_id)
        if record is None or (record.deleted_at is not None and not include_deleted):
            return None
        return _to_patient(record)

    async def _flush(self) -> None:
        try:
            await self._session.flush()
        except IntegrityError as error:
            await self._session.rollback()
            if "uq_patients_cedula_vigente" in str(error.orig):
                raise DomainError(
                    "cedula_already_exists", "Ya existe un paciente con esa cédula."
                ) from error
            raise

    async def add(self, patient: Patient) -> None:
        record = PatientRecord()
        _apply(record, patient)
        self._session.add(record)
        await self._flush()
        patient.record_number = record.record_number

    async def save(self, patient: Patient) -> None:
        record = await self._session.get(PatientRecord, patient.id)
        if record is None:
            raise LookupError(f"Paciente {patient.id} no existe")
        _apply(record, patient)
        await self._flush()

    async def search(
        self,
        *,
        query: str | None,
        status: PatientStatus | None,
        include_deleted: bool,
        page: int,
        per_page: int,
    ) -> tuple[list[Patient], int]:
        stmt = select(PatientRecord)
        if not include_deleted:
            stmt = stmt.where(PatientRecord.deleted_at.is_(None))
        if status is not None:
            stmt = stmt.where(PatientRecord.status == status.value)
        # Cada palabra debe aparecer en la cédula, el nombre o un teléfono, en cualquier orden.
        # También se compara sin guiones ni otros signos, para que "8123456" encuentre la
        # cédula "8-123-456". Con el volumen de una clínica (D-59) no hace falta otro índice.
        compact_text = func.regexp_replace(PatientRecord.search_text, COMPACT_PATTERN, "", "g")
        for term in normalize_search_text(query).split():
            condition: ColumnElement[bool] = PatientRecord.search_text.like(
                f"%{_escape_like(term)}%", escape="\\"
            )
            compact = compact_search_term(term)
            if compact:
                pattern = f"%{_escape_like(compact)}%"
                condition = or_(condition, compact_text.like(pattern, escape="\\"))
            stmt = stmt.where(condition)
        total = await self._session.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = await self._session.scalars(
            stmt.order_by(PatientRecord.last_name, PatientRecord.first_name, PatientRecord.id)
            .limit(per_page)
            .offset((page - 1) * per_page)
        )
        return [_to_patient(record) for record in rows], total or 0


class SqlMedicalHistoryRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, patient_id: UUID) -> MedicalHistory | None:
        record = await self._session.get(MedicalHistoryRecord, patient_id)
        if record is None:
            return None
        values = {name: getattr(record, name) for name in HISTORY_FIELDS}
        values["conditions"] = [MedicalCondition(code) for code in record.conditions]
        return MedicalHistory(
            patient_id=record.patient_id,
            updated_at=record.updated_at,
            updated_by=record.updated_by,
            **values,
        )

    async def upsert(self, history: MedicalHistory) -> None:
        record = await self._session.get(MedicalHistoryRecord, history.patient_id)
        if record is None:
            record = MedicalHistoryRecord(patient_id=history.patient_id)
            self._session.add(record)
        for name in HISTORY_FIELDS:
            setattr(record, name, getattr(history, name))
        record.conditions = [condition.value for condition in history.conditions]
        record.updated_at = history.updated_at
        record.updated_by = history.updated_by
        await self._session.flush()


class SqlConsentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, consent: Consent) -> None:
        self._session.add(
            ConsentRecord(
                id=consent.id,
                patient_id=consent.patient_id,
                consent_type=consent.consent_type.value,
                accepted=consent.accepted,
                accepted_on=consent.accepted_on,
                notes=consent.notes,
                recorded_by=consent.recorded_by,
                recorded_at=consent.recorded_at,
            )
        )
        await self._session.flush()

    async def list_for_patient(self, patient_id: UUID) -> list[Consent]:
        rows = await self._session.scalars(
            select(ConsentRecord)
            .where(ConsentRecord.patient_id == patient_id)
            .order_by(ConsentRecord.recorded_at.desc(), ConsentRecord.id)
        )
        return [
            Consent(
                id=r.id,
                patient_id=r.patient_id,
                consent_type=ConsentType(r.consent_type),
                accepted=r.accepted,
                accepted_on=r.accepted_on,
                recorded_by=r.recorded_by,
                recorded_at=r.recorded_at,
                notes=r.notes,
            )
            for r in rows
        ]
