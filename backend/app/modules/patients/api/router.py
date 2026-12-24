from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response

from app.modules.audit.api.reads import ReadAuditDep
from app.modules.identity.api.dependencies import (
    AdminUser,
    ClinicalStaff,
    ContextDep,
    SessionDep,
)
from app.modules.identity.domain.entities import Role
from app.modules.patients.api.schemas import (
    ConsentOut,
    ConsentsOut,
    CreatePatientRequest,
    HistoryIn,
    HistoryOut,
    PatientDetailOut,
    PatientOut,
    PatientSummaryOut,
    RecordConsentsRequest,
    UpdatePatientRequest,
)
from app.modules.patients.composition import (
    make_delete_patient,
    make_get_patient,
    make_record_consents,
    make_register_patient,
    make_restore_patient,
    make_search_patients,
    make_update_history,
    make_update_patient,
)
from app.modules.patients.domain.entities import PatientStatus
from app.shared.clinic_time import clinic_date
from app.shared.domain import DomainError
from app.shared.infrastructure import SystemClock
from app.shared.schemas import Page

router = APIRouter(prefix="/api/v1/patients", tags=["pacientes"])
_clock = SystemClock()


@router.get("", summary="Buscar pacientes")
async def search_patients(
    user: ClinicalStaff,
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    status: PatientStatus | None = None,
    include_deleted: bool = False,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 20,
) -> Page[PatientSummaryOut]:
    """Búsqueda por cédula, nombres o teléfono, sin importar tildes ni mayúsculas."""
    if include_deleted and Role.ADMIN not in user.roles:
        raise DomainError("forbidden", "Solo un administrador puede ver fichas borradas.")
    items, total = await make_search_patients(session).execute(
        query=q, status=status, include_deleted=include_deleted, page=page, per_page=per_page
    )
    return Page(
        items=[PatientSummaryOut.from_patient(p) for p in items],
        total=total,
        page=page,
        per_page=per_page,
    )


@router.post("", summary="Registrar un paciente", status_code=201)
async def register_patient(
    body: CreatePatientRequest, user: ClinicalStaff, session: SessionDep, ctx: ContextDep
) -> PatientDetailOut:
    detail = await make_register_patient(session).execute(
        user.id,
        data=body.patient_data(),
        history=body.history.model_dump() if body.history else None,
        consents=[c.to_input() for c in body.consents],
        ctx=ctx,
    )
    return PatientDetailOut.from_detail(detail, clinic_date(_clock.now()))


@router.get("/{patient_id}", summary="Consultar un paciente")
async def get_patient(
    patient_id: UUID, user: ClinicalStaff, session: SessionDep, audit: ReadAuditDep
) -> PatientDetailOut:
    """Ficha completa. Un administrador también ve las fichas borradas."""
    detail = await make_get_patient(session).execute(
        patient_id, include_deleted=Role.ADMIN in user.roles
    )
    await audit(patient_id, "patient")
    return PatientDetailOut.from_detail(detail, clinic_date(_clock.now()))


@router.patch("/{patient_id}", summary="Editar un paciente")
async def update_patient(
    patient_id: UUID,
    body: UpdatePatientRequest,
    user: ClinicalStaff,
    session: SessionDep,
    ctx: ContextDep,
) -> PatientOut:
    patient = await make_update_patient(session).execute(
        user.id, patient_id, changes=body.changes(), ctx=ctx
    )
    return PatientOut.from_patient(patient)


@router.delete("/{patient_id}", summary="Archivar un paciente", status_code=204)
async def delete_patient(
    patient_id: UUID, admin: AdminUser, session: SessionDep, ctx: ContextDep
) -> Response:
    await make_delete_patient(session).execute(admin.id, patient_id, ctx=ctx)
    return Response(status_code=204)


@router.post("/{patient_id}/restore", summary="Restaurar un paciente archivado")
async def restore_patient(
    patient_id: UUID, admin: AdminUser, session: SessionDep, ctx: ContextDep
) -> PatientOut:
    patient = await make_restore_patient(session).execute(admin.id, patient_id, ctx=ctx)
    return PatientOut.from_patient(patient)


@router.get("/{patient_id}/history", summary="Consultar la historia médica")
async def get_history(
    patient_id: UUID, _: ClinicalStaff, session: SessionDep, audit: ReadAuditDep
) -> HistoryOut | None:
    detail = await make_get_patient(session).execute(patient_id)
    await audit(patient_id, "history")
    return HistoryOut.from_history(detail.history) if detail.history else None


@router.put("/{patient_id}/history", summary="Guardar la historia médica")
async def update_history(
    patient_id: UUID, body: HistoryIn, user: ClinicalStaff, session: SessionDep, ctx: ContextDep
) -> HistoryOut:
    history = await make_update_history(session).execute(
        user.id, patient_id, changes=body.model_dump(exclude_unset=True), ctx=ctx
    )
    return HistoryOut.from_history(history)


@router.get("/{patient_id}/consents", summary="Consultar los consentimientos")
async def list_consents(
    patient_id: UUID, _: ClinicalStaff, session: SessionDep, audit: ReadAuditDep
) -> ConsentsOut:
    detail = await make_get_patient(session).execute(patient_id)
    await audit(patient_id, "consents")
    return ConsentsOut.from_consents(detail.consents)


@router.post("/{patient_id}/consents", summary="Registrar un consentimiento", status_code=201)
async def record_consents(
    patient_id: UUID,
    body: RecordConsentsRequest,
    user: ClinicalStaff,
    session: SessionDep,
    ctx: ContextDep,
) -> list[ConsentOut]:
    saved = await make_record_consents(session).execute(
        user.id, patient_id, items=[c.to_input() for c in body.consents], ctx=ctx
    )
    return [ConsentOut.from_consent(c) for c in saved]
