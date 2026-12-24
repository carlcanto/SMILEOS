from dataclasses import fields
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.agenda.infrastructure.orm import AppointmentRecord
from app.modules.clinical.domain.entities import (
    Addendum,
    ChartKind,
    ChartVersion,
    ClinicalDocument,
    DocumentType,
    Evolution,
    PlanItem,
    PlanItemStatus,
    Procedure,
    TreatmentPlan,
)
from app.modules.clinical.infrastructure.orm import (
    FK_EVOLUTION_PLAN_ITEM,
    FK_PAYMENT_PLAN_ITEM,
    UNIQUE_EVOLUTION_APPOINTMENT,
    UNIQUE_PROCEDURE_CODE,
    AddendumRecord,
    ChartRecord,
    ClinicalDocumentRecord,
    EvolutionRecord,
    PlanItemRecord,
    ProcedureRecord,
    TreatmentPlanRecord,
)
from app.shared.domain import DomainError

_CONSTRAINT_ERRORS = {
    UNIQUE_PROCEDURE_CODE: (
        "procedure_code_exists",
        "Ya existe un procedimiento con ese código.",
    ),
    UNIQUE_EVOLUTION_APPOINTMENT: (
        "evolution_already_recorded",
        "Esa cita ya tiene su evolución firmada; agregue una adenda.",
    ),
    FK_EVOLUTION_PLAN_ITEM: (
        "plan_item_locked",
        "La fase está citada en una evolución firmada y no se puede eliminar.",
    ),
    FK_PAYMENT_PLAN_ITEM: (
        "plan_item_locked",
        "La fase tiene cobros registrados y no se puede eliminar.",
    ),
}


async def _flush(session: AsyncSession, statement: Any = None) -> None:
    try:
        if statement is not None:
            await session.execute(statement)
        await session.flush()
    except IntegrityError as error:
        await session.rollback()
        detail = str(error.orig)
        for constraint, (code, message) in _CONSTRAINT_ERRORS.items():
            if f'"{constraint}"' in detail:
                raise DomainError(code, message) from error
        raise


def _copy(source: object, target: object, names: list[str]) -> None:
    for name in names:
        setattr(target, name, getattr(source, name))


# ---------------------------------------------------------------- catálogo

_PROCEDURE_FIELDS = [f.name for f in fields(Procedure)]


class SqlProcedureRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    @staticmethod
    def _to_entity(record: ProcedureRecord) -> Procedure:
        return Procedure(**{name: getattr(record, name) for name in _PROCEDURE_FIELDS})

    async def get(self, procedure_id: UUID) -> Procedure | None:
        record = await self._session.get(ProcedureRecord, procedure_id)
        return self._to_entity(record) if record else None

    async def add(self, procedure: Procedure) -> None:
        record = ProcedureRecord()
        _copy(procedure, record, _PROCEDURE_FIELDS)
        self._session.add(record)
        await _flush(self._session)

    async def save(self, procedure: Procedure) -> None:
        record = await self._session.get(ProcedureRecord, procedure.id)
        assert record is not None
        _copy(procedure, record, _PROCEDURE_FIELDS)
        await _flush(self._session)

    async def list_all(self, *, only_active: bool) -> list[Procedure]:
        query = select(ProcedureRecord).order_by(ProcedureRecord.code)
        if only_active:
            query = query.where(ProcedureRecord.active.is_(True))
        return [self._to_entity(r) for r in await self._session.scalars(query)]


# ---------------------------------------------------------------- planes

_ITEM_FIELDS = [f.name for f in fields(PlanItem) if f.name != "status"]


def _to_item(record: PlanItemRecord) -> PlanItem:
    values: dict[str, Any] = {name: getattr(record, name) for name in _ITEM_FIELDS}
    values["teeth"] = list(record.teeth or [])
    return PlanItem(status=PlanItemStatus(record.status), **values)


def _apply_item(item: PlanItem, record: PlanItemRecord) -> None:
    _copy(item, record, _ITEM_FIELDS)
    record.teeth = list(item.teeth)
    record.status = item.status.value


class SqlPlanRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _items(self, plan_ids: list[UUID]) -> dict[UUID, list[PlanItem]]:
        grouped: dict[UUID, list[PlanItem]] = {plan_id: [] for plan_id in plan_ids}
        if not plan_ids:
            return grouped
        rows = await self._session.scalars(
            select(PlanItemRecord)
            .where(PlanItemRecord.plan_id.in_(plan_ids))
            .order_by(PlanItemRecord.plan_id, PlanItemRecord.position)
        )
        for row in rows:
            grouped[row.plan_id].append(_to_item(row))
        return grouped

    @staticmethod
    def _to_plan(record: TreatmentPlanRecord, items: list[PlanItem]) -> TreatmentPlan:
        return TreatmentPlan(
            id=record.id,
            patient_id=record.patient_id,
            title=record.title,
            notes=record.notes,
            created_by=record.created_by,
            created_at=record.created_at,
            items=items,
        )

    async def get(self, plan_id: UUID) -> TreatmentPlan | None:
        record = await self._session.get(TreatmentPlanRecord, plan_id, populate_existing=True)
        if record is None:
            return None
        return self._to_plan(record, (await self._items([plan_id]))[plan_id])

    async def list_for_patient(self, patient_id: UUID) -> list[TreatmentPlan]:
        records = list(
            await self._session.scalars(
                select(TreatmentPlanRecord)
                .where(TreatmentPlanRecord.patient_id == patient_id)
                .order_by(TreatmentPlanRecord.created_at, TreatmentPlanRecord.id)
            )
        )
        items = await self._items([r.id for r in records])
        return [self._to_plan(r, items[r.id]) for r in records]

    async def add(self, plan: TreatmentPlan) -> None:
        self._session.add(
            TreatmentPlanRecord(
                id=plan.id,
                patient_id=plan.patient_id,
                title=plan.title,
                notes=plan.notes,
                created_by=plan.created_by,
            )
        )
        await _flush(self._session)

    async def save(self, plan: TreatmentPlan) -> None:
        record = await self._session.get(TreatmentPlanRecord, plan.id)
        assert record is not None
        record.title, record.notes = plan.title, plan.notes
        await _flush(self._session)

    async def get_item(self, item_id: UUID) -> PlanItem | None:
        record = await self._session.get(PlanItemRecord, item_id)
        return _to_item(record) if record else None

    async def add_item(self, item: PlanItem) -> None:
        record = PlanItemRecord()
        _apply_item(item, record)
        self._session.add(record)
        await _flush(self._session)

    async def save_item(self, item: PlanItem) -> None:
        record = await self._session.get(PlanItemRecord, item.id)
        assert record is not None
        _apply_item(item, record)
        await _flush(self._session)

    async def delete_item(self, item_id: UUID) -> None:
        await _flush(self._session, delete(PlanItemRecord).where(PlanItemRecord.id == item_id))

    async def item_patient(self, item_id: UUID) -> UUID | None:
        patient_id: UUID | None = await self._session.scalar(
            select(TreatmentPlanRecord.patient_id)
            .join(PlanItemRecord, PlanItemRecord.plan_id == TreatmentPlanRecord.id)
            .where(PlanItemRecord.id == item_id)
        )
        return patient_id


# ---------------------------------------------------------------- evoluciones

_EVOLUTION_FIELDS = [f.name for f in fields(Evolution) if f.name != "addenda"]
_ADDENDUM_FIELDS = [f.name for f in fields(Addendum)]


class SqlEvolutionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _addenda(self, evolution_ids: list[UUID]) -> dict[UUID, list[Addendum]]:
        grouped: dict[UUID, list[Addendum]] = {evolution_id: [] for evolution_id in evolution_ids}
        if not evolution_ids:
            return grouped
        rows = await self._session.scalars(
            select(AddendumRecord)
            .where(AddendumRecord.evolution_id.in_(evolution_ids))
            .order_by(AddendumRecord.created_at, AddendumRecord.id)
        )
        for row in rows:
            grouped[row.evolution_id].append(
                Addendum(**{name: getattr(row, name) for name in _ADDENDUM_FIELDS})
            )
        return grouped

    @staticmethod
    def _to_entity(record: EvolutionRecord, addenda: list[Addendum]) -> Evolution:
        values = {name: getattr(record, name) for name in _EVOLUTION_FIELDS}
        return Evolution(addenda=tuple(addenda), **values)

    async def add(self, evolution: Evolution) -> None:
        record = EvolutionRecord()
        _copy(evolution, record, _EVOLUTION_FIELDS)
        self._session.add(record)
        await _flush(self._session)

    async def get(self, evolution_id: UUID) -> Evolution | None:
        record = await self._session.get(EvolutionRecord, evolution_id)
        if record is None:
            return None
        return self._to_entity(record, (await self._addenda([evolution_id]))[evolution_id])

    async def list_for_patient(self, patient_id: UUID) -> list[Evolution]:
        records = list(
            await self._session.scalars(
                select(EvolutionRecord)
                .where(EvolutionRecord.patient_id == patient_id)
                .order_by(EvolutionRecord.signed_at.desc(), EvolutionRecord.id)
            )
        )
        addenda = await self._addenda([r.id for r in records])
        return [self._to_entity(r, addenda[r.id]) for r in records]

    async def add_addendum(self, addendum: Addendum) -> None:
        record = AddendumRecord()
        _copy(addendum, record, _ADDENDUM_FIELDS)
        self._session.add(record)
        await _flush(self._session)


# ---------------------------------------------------------------- documentos

_DOCUMENT_FIELDS = [f.name for f in fields(ClinicalDocument) if f.name != "document_type"]


def _to_document(record: ClinicalDocumentRecord) -> ClinicalDocument:
    values = {name: getattr(record, name) for name in _DOCUMENT_FIELDS}
    return ClinicalDocument(document_type=DocumentType(record.document_type), **values)


class SqlDocumentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, document: ClinicalDocument) -> None:
        record = ClinicalDocumentRecord(document_type=document.document_type.value)
        _copy(document, record, _DOCUMENT_FIELDS)
        self._session.add(record)
        await _flush(self._session)

    async def get(self, document_id: UUID, *, for_update: bool = False) -> ClinicalDocument | None:
        record = await self._session.get(
            ClinicalDocumentRecord,
            document_id,
            with_for_update=for_update,
            populate_existing=for_update,
        )
        return _to_document(record) if record else None

    async def save(self, document: ClinicalDocument) -> None:
        record = await self._session.get(ClinicalDocumentRecord, document.id)
        assert record is not None
        record.voided_at, record.void_reason = document.voided_at, document.void_reason
        await _flush(self._session)

    async def list_for_patient(self, patient_id: UUID) -> list[ClinicalDocument]:
        rows = await self._session.scalars(
            select(ClinicalDocumentRecord)
            .where(ClinicalDocumentRecord.patient_id == patient_id)
            .order_by(ClinicalDocumentRecord.issued_at.desc(), ClinicalDocumentRecord.id)
        )
        return [_to_document(r) for r in rows]


# ---------------------------------------------------------------- odontograma y periodontograma

_CHART_FIELDS = [f.name for f in fields(ChartVersion) if f.name != "kind"]


def _to_chart(record: ChartRecord) -> ChartVersion:
    values = {name: getattr(record, name) for name in _CHART_FIELDS}
    return ChartVersion(kind=ChartKind(record.kind), **values)


class SqlChartRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, version: ChartVersion) -> None:
        record = ChartRecord(kind=version.kind.value)
        _copy(version, record, _CHART_FIELDS)
        self._session.add(record)
        await _flush(self._session)

    def _query(self, kind: ChartKind, patient_id: UUID) -> Any:
        return (
            select(ChartRecord)
            .where(ChartRecord.kind == kind.value, ChartRecord.patient_id == patient_id)
            .order_by(ChartRecord.recorded_at.desc(), ChartRecord.id)
        )

    async def latest(self, kind: ChartKind, patient_id: UUID) -> ChartVersion | None:
        record = await self._session.scalar(self._query(kind, patient_id).limit(1))
        return _to_chart(record) if record else None

    async def history(self, kind: ChartKind, patient_id: UUID) -> list[ChartVersion]:
        return [_to_chart(r) for r in await self._session.scalars(self._query(kind, patient_id))]

    async def get(self, version_id: UUID) -> ChartVersion | None:
        record = await self._session.get(ChartRecord, version_id)
        return _to_chart(record) if record else None


class SqlAppointmentOwner:
    """Lectura mínima de la agenda: de quién es una cita."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def patient_of(self, appointment_id: UUID) -> UUID | None:
        patient_id: UUID | None = await self._session.scalar(
            select(AppointmentRecord.patient_id).where(AppointmentRecord.id == appointment_id)
        )
        return patient_id
