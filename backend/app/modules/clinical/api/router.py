"""API del expediente clínico.

Permisos [POR CONFIRMAR, D-18]: el contenido clínico (evoluciones, documentos, odontograma
y periodontograma) lo leen y escriben odontólogos y administradores; recepción ve el
catálogo y los planes de tratamiento (para cotizar y agendar) pero no los modifica.
"""

from uuid import UUID

from fastapi import APIRouter

from app.modules.audit.api.reads import ReadAuditDep
from app.modules.clinical.api.schemas import (
    AddendumIn,
    ChartVersionOut,
    DocumentIn,
    DocumentOut,
    EvolutionIn,
    EvolutionOut,
    OdontogramIn,
    OdontogramOut,
    PeriodontogramIn,
    PeriodontogramOut,
    PlanIn,
    PlanItemIn,
    PlanItemPatch,
    PlanOut,
    PlanPatch,
    ProcedureIn,
    ProcedureOut,
    ProcedurePatch,
    VoidIn,
)
from app.modules.clinical.application.use_cases import EvolutionInput
from app.modules.clinical.composition import (
    make_add_addendum,
    make_add_plan_item,
    make_chart_history,
    make_create_plan,
    make_create_procedure,
    make_delete_plan_item,
    make_get_chart_version,
    make_get_document,
    make_get_evolution,
    make_get_plan,
    make_issue_document,
    make_latest_chart,
    make_list_documents,
    make_list_evolutions,
    make_list_plans,
    make_list_procedures,
    make_record_chart,
    make_record_evolution,
    make_update_plan,
    make_update_plan_item,
    make_update_procedure,
    make_void_document,
)
from app.modules.clinical.domain.entities import ChartKind
from app.modules.identity.api.dependencies import (
    AdminUser,
    ClinicalStaff,
    ContextDep,
    DentistOrAdmin,
    SessionDep,
)

router = APIRouter(prefix="/api/v1/clinical", tags=["expediente"])


# ---------------------------------------------------------------- catálogo


@router.get("/procedures", summary="Listar el catálogo de procedimientos")
async def list_procedures(
    _: ClinicalStaff, session: SessionDep, include_inactive: bool = False
) -> list[ProcedureOut]:
    items = await make_list_procedures(session).execute(only_active=not include_inactive)
    return [ProcedureOut.build(p) for p in items]


@router.post("/procedures", summary="Agregar un procedimiento al catálogo", status_code=201)
async def create_procedure(
    body: ProcedureIn, admin: AdminUser, session: SessionDep, ctx: ContextDep
) -> ProcedureOut:
    procedure = await make_create_procedure(session).execute(admin.id, body.to_procedure(), ctx)
    return ProcedureOut.build(procedure)


@router.patch("/procedures/{procedure_id}", summary="Editar un procedimiento del catálogo")
async def update_procedure(
    procedure_id: UUID,
    body: ProcedurePatch,
    admin: AdminUser,
    session: SessionDep,
    ctx: ContextDep,
) -> ProcedureOut:
    procedure = await make_update_procedure(session).execute(
        admin.id, procedure_id, body.changes(), ctx
    )
    return ProcedureOut.build(procedure)


# ---------------------------------------------------------------- planes


@router.get(
    "/patients/{patient_id}/plans", summary="Listar los planes de tratamiento de un paciente"
)
async def list_plans(
    patient_id: UUID, _: ClinicalStaff, session: SessionDep, audit: ReadAuditDep
) -> list[PlanOut]:
    plans = await make_list_plans(session).execute(patient_id)
    await audit(patient_id, "plans")
    return [PlanOut.build(p) for p in plans]


@router.post(
    "/patients/{patient_id}/plans", summary="Crear un plan de tratamiento", status_code=201
)
async def create_plan(
    patient_id: UUID, body: PlanIn, user: DentistOrAdmin, session: SessionDep, ctx: ContextDep
) -> PlanOut:
    plan = await make_create_plan(session).execute(user.id, body.to_plan(patient_id, user.id), ctx)
    return PlanOut.build(plan)


@router.get("/plans/{plan_id}", summary="Consultar un plan de tratamiento")
async def get_plan(
    plan_id: UUID, _: ClinicalStaff, session: SessionDep, audit: ReadAuditDep
) -> PlanOut:
    plan = await make_get_plan(session).execute(plan_id)
    await audit(plan.patient_id, "plan", plan_id)
    return PlanOut.build(plan)


@router.patch("/plans/{plan_id}", summary="Editar un plan de tratamiento")
async def update_plan(
    plan_id: UUID, body: PlanPatch, user: DentistOrAdmin, session: SessionDep, ctx: ContextDep
) -> PlanOut:
    plan = await make_update_plan(session).execute(user.id, plan_id, body.changes(), ctx)
    return PlanOut.build(plan)


@router.post("/plans/{plan_id}/items", summary="Agregar un procedimiento al plan", status_code=201)
async def add_plan_item(
    plan_id: UUID, body: PlanItemIn, user: DentistOrAdmin, session: SessionDep, ctx: ContextDep
) -> PlanOut:
    plan = await make_add_plan_item(session).execute(user.id, plan_id, body.to_item(plan_id), ctx)
    return PlanOut.build(plan)


@router.patch("/plans/{plan_id}/items/{item_id}", summary="Editar un procedimiento del plan")
async def update_plan_item(
    plan_id: UUID,
    item_id: UUID,
    body: PlanItemPatch,
    user: DentistOrAdmin,
    session: SessionDep,
    ctx: ContextDep,
) -> PlanOut:
    plan = await make_update_plan_item(session).execute(
        user.id, plan_id, item_id, body.changes(), ctx
    )
    return PlanOut.build(plan)


@router.delete("/plans/{plan_id}/items/{item_id}", summary="Quitar un procedimiento del plan")
async def delete_plan_item(
    plan_id: UUID, item_id: UUID, user: DentistOrAdmin, session: SessionDep, ctx: ContextDep
) -> PlanOut:
    """Solo fases en estado «propuesto»."""
    plan = await make_delete_plan_item(session).execute(user.id, plan_id, item_id, ctx)
    return PlanOut.build(plan)


# ---------------------------------------------------------------- evoluciones


@router.get("/patients/{patient_id}/evolutions", summary="Listar las evoluciones de un paciente")
async def list_evolutions(
    patient_id: UUID, _: DentistOrAdmin, session: SessionDep, audit: ReadAuditDep
) -> list[EvolutionOut]:
    items = await make_list_evolutions(session).execute(patient_id)
    await audit(patient_id, "evolutions")
    return [EvolutionOut.build(e) for e in items]


@router.post(
    "/patients/{patient_id}/evolutions", summary="Registrar una evolución", status_code=201
)
async def record_evolution(
    patient_id: UUID,
    body: EvolutionIn,
    user: DentistOrAdmin,
    session: SessionDep,
    ctx: ContextDep,
) -> EvolutionOut:
    """Firma la nota de la visita. Queda cerrada: después solo se agregan adendas. Si
    viene con ``appointment_id``, la cita queda «atendida» en la misma operación."""
    data = EvolutionInput(
        patient_id=patient_id,
        findings=body.findings,
        procedure=body.procedure,
        instructions=body.instructions,
        signature_name=body.signature_name,
        appointment_id=body.appointment_id,
        plan_item_id=body.plan_item_id,
        plan_item_status=body.plan_item_status,
    )
    evolution = await make_record_evolution(session).execute(user.id, data, ctx)
    return EvolutionOut.build(evolution)


@router.get("/evolutions/{evolution_id}", summary="Consultar una evolución")
async def get_evolution(
    evolution_id: UUID, _: DentistOrAdmin, session: SessionDep, audit: ReadAuditDep
) -> EvolutionOut:
    evolution = await make_get_evolution(session).execute(evolution_id)
    await audit(evolution.patient_id, "evolution", evolution_id)
    return EvolutionOut.build(evolution)


@router.post(
    "/evolutions/{evolution_id}/addenda",
    summary="Agregar una adenda a una evolución",
    status_code=201,
)
async def add_addendum(
    evolution_id: UUID,
    body: AddendumIn,
    user: DentistOrAdmin,
    session: SessionDep,
    ctx: ContextDep,
) -> EvolutionOut:
    evolution = await make_add_addendum(session).execute(user.id, evolution_id, body.text, ctx)
    return EvolutionOut.build(evolution)


# ---------------------------------------------------------------- documentos


@router.get(
    "/patients/{patient_id}/documents", summary="Listar los documentos clínicos de un paciente"
)
async def list_documents(
    patient_id: UUID, _: DentistOrAdmin, session: SessionDep, audit: ReadAuditDep
) -> list[DocumentOut]:
    items = await make_list_documents(session).execute(patient_id)
    await audit(patient_id, "documents")
    return [DocumentOut.build(d) for d in items]


@router.post(
    "/patients/{patient_id}/documents", summary="Registrar un documento clínico", status_code=201
)
async def issue_document(
    patient_id: UUID,
    body: DocumentIn,
    user: DentistOrAdmin,
    session: SessionDep,
    ctx: ContextDep,
) -> DocumentOut:
    document = await make_issue_document(session).execute(
        user.id,
        patient_id=patient_id,
        document_type=body.document_type,
        title=body.title,
        content=body.content,
        appointment_id=body.appointment_id,
        ctx=ctx,
    )
    return DocumentOut.build(document)


@router.get("/documents/{document_id}", summary="Consultar un documento clínico")
async def get_document(
    document_id: UUID, _: DentistOrAdmin, session: SessionDep, audit: ReadAuditDep
) -> DocumentOut:
    document = await make_get_document(session).execute(document_id)
    await audit(document.patient_id, "document", document_id)
    return DocumentOut.build(document)


@router.post("/documents/{document_id}/void", summary="Anular un documento clínico")
async def void_document(
    document_id: UUID, body: VoidIn, user: DentistOrAdmin, session: SessionDep, ctx: ContextDep
) -> DocumentOut:
    document = await make_void_document(session).execute(user.id, document_id, body.reason, ctx)
    return DocumentOut.build(document)


# ---------------------------------------------------------------- odontograma


@router.get("/patients/{patient_id}/odontogram", summary="Consultar el odontograma vigente")
async def latest_odontogram(
    patient_id: UUID, _: DentistOrAdmin, session: SessionDep, audit: ReadAuditDep
) -> OdontogramOut | None:
    """La versión más reciente, o ``null`` si el paciente aún no tiene odontograma."""
    version = await make_latest_chart(session).execute(ChartKind.ODONTOGRAM, patient_id)
    await audit(patient_id, "odontogram")
    return OdontogramOut.build(version) if version else None


@router.put(
    "/patients/{patient_id}/odontogram",
    summary="Guardar una versión del odontograma",
    status_code=201,
)
async def record_odontogram(
    patient_id: UUID,
    body: OdontogramIn,
    user: DentistOrAdmin,
    session: SessionDep,
    ctx: ContextDep,
) -> OdontogramOut:
    """Guarda una versión nueva; las anteriores quedan en el historial."""
    version = await make_record_chart(session).execute(
        user.id,
        kind=ChartKind.ODONTOGRAM,
        patient_id=patient_id,
        data=body.data.model_dump(mode="json"),
        notes=body.notes,
        ctx=ctx,
    )
    return OdontogramOut.build(version)


@router.get(
    "/patients/{patient_id}/odontogram/history", summary="Listar las versiones del odontograma"
)
async def odontogram_history(
    patient_id: UUID, _: DentistOrAdmin, session: SessionDep, audit: ReadAuditDep
) -> list[ChartVersionOut]:
    items = await make_chart_history(session).execute(ChartKind.ODONTOGRAM, patient_id)
    await audit(patient_id, "odontogram_history")
    return [ChartVersionOut.model_validate(v, from_attributes=True) for v in items]


@router.get("/odontogram/versions/{version_id}", summary="Consultar una versión del odontograma")
async def odontogram_version(
    version_id: UUID, _: DentistOrAdmin, session: SessionDep, audit: ReadAuditDep
) -> OdontogramOut:
    version = await make_get_chart_version(session).execute(ChartKind.ODONTOGRAM, version_id)
    await audit(version.patient_id, "odontogram", version_id)
    return OdontogramOut.build(version)


# ---------------------------------------------------------------- periodontograma


@router.get("/patients/{patient_id}/periodontogram", summary="Consultar el periodontograma vigente")
async def latest_periodontogram(
    patient_id: UUID, _: DentistOrAdmin, session: SessionDep, audit: ReadAuditDep
) -> PeriodontogramOut | None:
    version = await make_latest_chart(session).execute(ChartKind.PERIODONTOGRAM, patient_id)
    await audit(patient_id, "periodontogram")
    return PeriodontogramOut.build(version) if version else None


@router.put(
    "/patients/{patient_id}/periodontogram",
    summary="Guardar una versión del periodontograma",
    status_code=201,
)
async def record_periodontogram(
    patient_id: UUID,
    body: PeriodontogramIn,
    user: DentistOrAdmin,
    session: SessionDep,
    ctx: ContextDep,
) -> PeriodontogramOut:
    version = await make_record_chart(session).execute(
        user.id,
        kind=ChartKind.PERIODONTOGRAM,
        patient_id=patient_id,
        data=body.data.model_dump(mode="json"),
        notes=body.notes,
        ctx=ctx,
    )
    return PeriodontogramOut.build(version)


@router.get(
    "/patients/{patient_id}/periodontogram/history",
    summary="Listar las versiones del periodontograma",
)
async def periodontogram_history(
    patient_id: UUID, _: DentistOrAdmin, session: SessionDep, audit: ReadAuditDep
) -> list[ChartVersionOut]:
    items = await make_chart_history(session).execute(ChartKind.PERIODONTOGRAM, patient_id)
    await audit(patient_id, "periodontogram_history")
    return [ChartVersionOut.model_validate(v, from_attributes=True) for v in items]


@router.get(
    "/periodontogram/versions/{version_id}", summary="Consultar una versión del periodontograma"
)
async def periodontogram_version(
    version_id: UUID, _: DentistOrAdmin, session: SessionDep, audit: ReadAuditDep
) -> PeriodontogramOut:
    version = await make_get_chart_version(session).execute(ChartKind.PERIODONTOGRAM, version_id)
    await audit(version.patient_id, "periodontogram", version_id)
    return PeriodontogramOut.build(version)
