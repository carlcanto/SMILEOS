"""Raíz de composición de pacientes: une los casos de uso con sus adaptadores."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.infrastructure.recorder import SqlAuditRecorder
from app.modules.patients.application.use_cases import (
    DeletePatient,
    EnsurePatientExists,
    GetPatient,
    RecordConsents,
    RegisterPatient,
    RestorePatient,
    SearchPatients,
    UpdateMedicalHistory,
    UpdatePatient,
)
from app.modules.patients.infrastructure.repositories import (
    SqlConsentRepository,
    SqlMedicalHistoryRepository,
    SqlPatientRepository,
)
from app.shared.infrastructure import SqlUnitOfWork, SystemClock
from app.shared.ports import Clock

_CLOCK = SystemClock()


def _args(
    session: AsyncSession, clock: Clock | None = None
) -> tuple[
    SqlPatientRepository,
    SqlMedicalHistoryRepository,
    SqlConsentRepository,
    SqlAuditRecorder,
    SqlUnitOfWork,
    Clock,
]:
    return (
        SqlPatientRepository(session),
        SqlMedicalHistoryRepository(session),
        SqlConsentRepository(session),
        SqlAuditRecorder(session),
        SqlUnitOfWork(session),
        clock or _CLOCK,
    )


def make_register_patient(session: AsyncSession) -> RegisterPatient:
    return RegisterPatient(*_args(session))


def make_get_patient(session: AsyncSession) -> GetPatient:
    return GetPatient(*_args(session))


def make_search_patients(session: AsyncSession) -> SearchPatients:
    return SearchPatients(SqlPatientRepository(session))


def make_update_patient(session: AsyncSession) -> UpdatePatient:
    return UpdatePatient(*_args(session))


def make_delete_patient(session: AsyncSession) -> DeletePatient:
    return DeletePatient(*_args(session))


def make_restore_patient(session: AsyncSession) -> RestorePatient:
    return RestorePatient(*_args(session))


def make_update_history(session: AsyncSession) -> UpdateMedicalHistory:
    return UpdateMedicalHistory(*_args(session))


def make_record_consents(session: AsyncSession) -> RecordConsents:
    return RecordConsents(*_args(session))


def make_ensure_patient(session: AsyncSession) -> EnsurePatientExists:
    """Para otros módulos: comprobar que un paciente existe sin conocer su persistencia."""
    return EnsurePatientExists(SqlPatientRepository(session))
