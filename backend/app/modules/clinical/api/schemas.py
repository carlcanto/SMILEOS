from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

from app.modules.clinical.api.charts import (
    OdontogramData,
    PeriodontogramData,
    PerioSummary,
    perio_summary,
)
from app.modules.clinical.domain.entities import (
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
from app.shared.domain import DomainError
from app.shared.schemas import OptText60, OptText500, OptText2000, Reason500

Code20 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]
Text120 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Text4000 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
Text10000 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)]
Money = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]
Teeth = Annotated[list[int], Field(max_length=52)]


def _no_nulls(values: dict[str, Any], required: tuple[str, ...]) -> dict[str, Any]:
    for name in required:
        if name in values and values[name] is None:
            raise DomainError("required_field", f"El campo {name} no puede quedar vacío.")
    return values


# ---------------------------------------------------------------- catálogo


class ProcedureIn(BaseModel):
    code: Code20
    name: Text120
    category: OptText60 = None
    default_price: Money | None = None

    def to_procedure(self) -> Procedure:
        return Procedure(
            code=self.code,
            name=self.name,
            category=self.category,
            default_price=self.default_price,
        )


class ProcedurePatch(BaseModel):
    name: Text120 | None = None
    category: OptText60 = None
    default_price: Money | None = None
    active: bool | None = None

    def changes(self) -> dict[str, Any]:
        return _no_nulls(self.model_dump(exclude_unset=True), ("name", "active"))


class ProcedureOut(BaseModel):
    id: UUID
    code: str
    name: str
    category: str | None
    default_price: Decimal | None
    active: bool

    @classmethod
    def build(cls, p: Procedure) -> "ProcedureOut":
        return cls(
            id=p.id,
            code=p.code,
            name=p.name,
            category=p.category,
            default_price=p.default_price,
            active=p.active,
        )


# ---------------------------------------------------------------- planes


class PlanItemIn(BaseModel):
    phase: Text120
    description: Text4000
    teeth: Teeth = []
    procedure_id: UUID | None = None
    procedures: OptText2000 = None
    status: PlanItemStatus = PlanItemStatus.PROPUESTO
    estimated_cost: Money = Decimal("0")
    start_date: date | None = None
    end_date: date | None = None
    notes: OptText2000 = None

    def to_item(self, plan_id: UUID) -> PlanItem:
        return PlanItem(plan_id=plan_id, position=0, **self.model_dump())


class PlanItemPatch(BaseModel):
    phase: Text120 | None = None
    description: Text4000 | None = None
    teeth: Teeth | None = None
    procedure_id: UUID | None = None
    procedures: OptText2000 = None
    status: PlanItemStatus | None = None
    estimated_cost: Money | None = None
    start_date: date | None = None
    end_date: date | None = None
    notes: OptText2000 = None

    def changes(self) -> dict[str, Any]:
        return _no_nulls(
            self.model_dump(exclude_unset=True),
            ("phase", "description", "teeth", "status", "estimated_cost"),
        )


class PlanIn(BaseModel):
    title: Text120
    notes: OptText2000 = None
    items: Annotated[list[PlanItemIn], Field(max_length=50)] = []

    def to_plan(self, patient_id: UUID, author_id: UUID) -> TreatmentPlan:
        plan = TreatmentPlan(
            patient_id=patient_id, title=self.title, notes=self.notes, created_by=author_id
        )
        plan.items = [item.to_item(plan.id) for item in self.items]
        return plan


class PlanPatch(BaseModel):
    title: Text120 | None = None
    notes: OptText2000 = None

    def changes(self) -> dict[str, Any]:
        return _no_nulls(self.model_dump(exclude_unset=True), ("title",))


class PlanItemOut(BaseModel):
    id: UUID
    position: int
    phase: str
    description: str
    teeth: list[int]
    procedure_id: UUID | None
    procedures: str | None
    status: PlanItemStatus
    estimated_cost: Decimal
    start_date: date | None
    end_date: date | None
    notes: str | None


class PlanOut(BaseModel):
    id: UUID
    patient_id: UUID
    title: str
    notes: str | None
    created_by: UUID | None
    created_at: datetime | None
    total_estimated: Decimal
    progress_percent: int
    items: list[PlanItemOut]

    @classmethod
    def build(cls, plan: TreatmentPlan) -> "PlanOut":
        return cls(
            id=plan.id,
            patient_id=plan.patient_id,
            title=plan.title,
            notes=plan.notes,
            created_by=plan.created_by,
            created_at=plan.created_at,
            total_estimated=plan.total_estimated,
            progress_percent=plan.progress_percent,
            items=[PlanItemOut.model_validate(item, from_attributes=True) for item in plan.items],
        )


# ---------------------------------------------------------------- evoluciones


class EvolutionIn(BaseModel):
    findings: Text10000
    procedure: Text10000
    instructions: Text4000
    signature_name: Text120
    confirmed: Literal[True] = Field(
        description="Debe ser true: quien firma confirma que la nota queda cerrada."
    )
    appointment_id: UUID | None = None
    plan_item_id: UUID | None = None
    plan_item_status: PlanItemStatus | None = None


class AddendumIn(BaseModel):
    text: Text4000


class AddendumOut(BaseModel):
    id: UUID
    text: str
    author_id: UUID
    created_at: datetime


class EvolutionOut(BaseModel):
    id: UUID
    patient_id: UUID
    appointment_id: UUID | None
    plan_item_id: UUID | None
    author_id: UUID
    findings: str
    procedure: str
    instructions: str
    signature_name: str
    signed_at: datetime
    addenda: list[AddendumOut]

    @classmethod
    def build(cls, e: Evolution) -> "EvolutionOut":
        return cls(
            id=e.id,
            patient_id=e.patient_id,
            appointment_id=e.appointment_id,
            plan_item_id=e.plan_item_id,
            author_id=e.author_id,
            findings=e.findings,
            procedure=e.procedure,
            instructions=e.instructions,
            signature_name=e.signature_name,
            signed_at=e.signed_at,
            addenda=[AddendumOut.model_validate(a, from_attributes=True) for a in e.addenda],
        )


# ---------------------------------------------------------------- documentos


class DocumentIn(BaseModel):
    document_type: DocumentType
    title: Text120
    content: Text10000
    appointment_id: UUID | None = None


class VoidIn(BaseModel):
    reason: Reason500


class DocumentOut(BaseModel):
    id: UUID
    patient_id: UUID
    appointment_id: UUID | None
    document_type: DocumentType
    title: str
    content: str
    issued_by: UUID
    issued_at: datetime
    voided_at: datetime | None
    void_reason: str | None

    @classmethod
    def build(cls, d: ClinicalDocument) -> "DocumentOut":
        return cls.model_validate(d, from_attributes=True)


# ---------------------------------------------------------------- odontograma y periodontograma


class OdontogramIn(BaseModel):
    data: OdontogramData
    notes: OptText500 = None


class PeriodontogramIn(BaseModel):
    data: PeriodontogramData
    notes: OptText500 = None


class _ChartOut(BaseModel):
    id: UUID
    patient_id: UUID
    recorded_by: UUID
    recorded_at: datetime
    notes: str | None


class OdontogramOut(_ChartOut):
    data: OdontogramData

    @classmethod
    def build(cls, v: ChartVersion) -> "OdontogramOut":
        assert v.kind is ChartKind.ODONTOGRAM
        return cls(
            id=v.id,
            patient_id=v.patient_id,
            recorded_by=v.recorded_by,
            recorded_at=v.recorded_at,
            notes=v.notes,
            data=OdontogramData.model_validate(v.data),
        )


class PeriodontogramOut(_ChartOut):
    data: PeriodontogramData
    summary: PerioSummary

    @classmethod
    def build(cls, v: ChartVersion) -> "PeriodontogramOut":
        assert v.kind is ChartKind.PERIODONTOGRAM
        data = PeriodontogramData.model_validate(v.data)
        return cls(
            id=v.id,
            patient_id=v.patient_id,
            recorded_by=v.recorded_by,
            recorded_at=v.recorded_at,
            notes=v.notes,
            data=data,
            summary=perio_summary(data),
        )


class ChartVersionOut(BaseModel):
    """Entrada del historial: sin el contenido, para listar rápido."""

    id: UUID
    recorded_by: UUID
    recorded_at: datetime
    notes: str | None
