"""Raíz de composición del expediente clínico."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.agenda.composition import make_mark_attended
from app.modules.audit.infrastructure.recorder import SqlAuditRecorder
from app.modules.clinical.application.use_cases import (
    AddAddendum,
    AddPlanItem,
    ChartHistory,
    ClinicalDeps,
    CreatePlan,
    CreateProcedure,
    DeletePlanItem,
    GetChartVersion,
    GetDocument,
    GetEvolution,
    GetPlan,
    IssueDocument,
    LatestChart,
    ListDocuments,
    ListEvolutions,
    ListPlans,
    ListProcedures,
    RecordChart,
    RecordEvolution,
    UpdatePlan,
    UpdatePlanItem,
    UpdateProcedure,
    VoidDocument,
)
from app.modules.clinical.infrastructure.repositories import (
    SqlAppointmentOwner,
    SqlChartRepository,
    SqlDocumentRepository,
    SqlEvolutionRepository,
    SqlPlanRepository,
    SqlProcedureRepository,
)
from app.modules.patients.composition import make_ensure_patient
from app.shared.infrastructure import SqlUnitOfWork, SystemClock
from app.shared.ports import Clock

_CLOCK = SystemClock()


def make_deps(session: AsyncSession, clock: Clock | None = None) -> ClinicalDeps:
    return ClinicalDeps(
        procedures=SqlProcedureRepository(session),
        plans=SqlPlanRepository(session),
        evolutions=SqlEvolutionRepository(session),
        documents=SqlDocumentRepository(session),
        charts=SqlChartRepository(session),
        patients=make_ensure_patient(session),
        attendance=make_mark_attended(session),
        appointments=SqlAppointmentOwner(session),
        audit=SqlAuditRecorder(session),
        uow=SqlUnitOfWork(session),
        clock=clock or _CLOCK,
    )


def make_create_procedure(session: AsyncSession) -> CreateProcedure:
    return CreateProcedure(make_deps(session))


def make_update_procedure(session: AsyncSession) -> UpdateProcedure:
    return UpdateProcedure(make_deps(session))


def make_list_procedures(session: AsyncSession) -> ListProcedures:
    return ListProcedures(make_deps(session))


def make_create_plan(session: AsyncSession) -> CreatePlan:
    return CreatePlan(make_deps(session))


def make_get_plan(session: AsyncSession) -> GetPlan:
    return GetPlan(make_deps(session))


def make_list_plans(session: AsyncSession) -> ListPlans:
    return ListPlans(make_deps(session))


def make_update_plan(session: AsyncSession) -> UpdatePlan:
    return UpdatePlan(make_deps(session))


def make_add_plan_item(session: AsyncSession) -> AddPlanItem:
    return AddPlanItem(make_deps(session))


def make_update_plan_item(session: AsyncSession) -> UpdatePlanItem:
    return UpdatePlanItem(make_deps(session))


def make_delete_plan_item(session: AsyncSession) -> DeletePlanItem:
    return DeletePlanItem(make_deps(session))


def make_record_evolution(session: AsyncSession, clock: Clock | None = None) -> RecordEvolution:
    return RecordEvolution(make_deps(session, clock))


def make_list_evolutions(session: AsyncSession) -> ListEvolutions:
    return ListEvolutions(make_deps(session))


def make_get_evolution(session: AsyncSession) -> GetEvolution:
    return GetEvolution(make_deps(session))


def make_add_addendum(session: AsyncSession) -> AddAddendum:
    return AddAddendum(make_deps(session))


def make_issue_document(session: AsyncSession) -> IssueDocument:
    return IssueDocument(make_deps(session))


def make_get_document(session: AsyncSession) -> GetDocument:
    return GetDocument(make_deps(session))


def make_list_documents(session: AsyncSession) -> ListDocuments:
    return ListDocuments(make_deps(session))


def make_void_document(session: AsyncSession) -> VoidDocument:
    return VoidDocument(make_deps(session))


def make_record_chart(session: AsyncSession) -> RecordChart:
    return RecordChart(make_deps(session))


def make_latest_chart(session: AsyncSession) -> LatestChart:
    return LatestChart(make_deps(session))


def make_chart_history(session: AsyncSession) -> ChartHistory:
    return ChartHistory(make_deps(session))


def make_get_chart_version(session: AsyncSession) -> GetChartVersion:
    return GetChartVersion(make_deps(session))
