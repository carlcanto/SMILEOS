"""Expediente clínico: catálogo de procedimientos, planes de tratamiento, evoluciones,
documentos clínicos, odontograma y periodontograma.

Las evoluciones son notas firmadas: no se editan ni se borran (la base lo impide); una
corrección se agrega como adenda. El odontograma y el periodontograma se guardan como
versiones: cada registro nuevo conserva los anteriores para compararlos en el tiempo.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4


@dataclass
class Procedure:
    code: str
    name: str
    category: str | None = None
    default_price: Decimal | None = None
    active: bool = True
    id: UUID = field(default_factory=uuid4)


class PlanItemStatus(StrEnum):
    PROPUESTO = "propuesto"
    APROBADO = "aprobado"
    EN_PROCESO = "en_proceso"
    COMPLETADO = "completado"


@dataclass
class PlanItem:
    plan_id: UUID
    position: int
    phase: str
    description: str
    teeth: list[int] = field(default_factory=list)
    procedure_id: UUID | None = None
    procedures: str | None = None
    status: PlanItemStatus = PlanItemStatus.PROPUESTO
    estimated_cost: Decimal = Decimal("0")
    start_date: date | None = None
    end_date: date | None = None
    notes: str | None = None
    id: UUID = field(default_factory=uuid4)


@dataclass
class TreatmentPlan:
    patient_id: UUID
    title: str
    created_by: UUID | None
    notes: str | None = None
    items: list[PlanItem] = field(default_factory=list)
    created_at: datetime | None = None
    id: UUID = field(default_factory=uuid4)

    @property
    def total_estimated(self) -> Decimal:
        return sum((item.estimated_cost for item in self.items), Decimal("0"))

    @property
    def progress_percent(self) -> int:
        if not self.items:
            return 0
        done = sum(1 for item in self.items if item.status is PlanItemStatus.COMPLETADO)
        return round(done * 100 / len(self.items))


PLAN_ITEM_EDITABLE = (
    "phase",
    "description",
    "teeth",
    "procedure_id",
    "procedures",
    "status",
    "estimated_cost",
    "start_date",
    "end_date",
    "notes",
)


@dataclass(frozen=True)
class Addendum:
    evolution_id: UUID
    text: str
    author_id: UUID
    created_at: datetime
    id: UUID = field(default_factory=uuid4)


@dataclass(frozen=True)
class Evolution:
    """Nota clínica de una visita, firmada por quien la escribe."""

    patient_id: UUID
    author_id: UUID
    findings: str
    procedure: str
    instructions: str
    signature_name: str
    signed_at: datetime
    appointment_id: UUID | None = None
    plan_item_id: UUID | None = None
    addenda: tuple[Addendum, ...] = ()
    id: UUID = field(default_factory=uuid4)


class DocumentType(StrEnum):
    RECETA = "receta"
    REFERENCIA = "referencia"
    INCAPACIDAD = "incapacidad"
    CONSENTIMIENTO = "consentimiento"
    CONSTANCIA = "constancia"


@dataclass
class ClinicalDocument:
    patient_id: UUID
    document_type: DocumentType
    title: str
    content: str
    issued_by: UUID
    issued_at: datetime
    appointment_id: UUID | None = None
    voided_at: datetime | None = None
    void_reason: str | None = None
    id: UUID = field(default_factory=uuid4)


class ChartKind(StrEnum):
    ODONTOGRAM = "odontogram"
    PERIODONTOGRAM = "periodontogram"


@dataclass(frozen=True)
class ChartVersion:
    """Una versión del odontograma o del periodontograma. ``data`` ya viene validado por
    el esquema de la API; aquí se guarda tal cual."""

    kind: ChartKind
    patient_id: UUID
    data: dict[str, Any]
    recorded_by: UUID
    recorded_at: datetime
    notes: str | None = None
    id: UUID = field(default_factory=uuid4)


# --- dientes (notación FDI) ---------------------------------------------------------------------

PERMANENT_TEETH = frozenset(q * 10 + n for q in (1, 2, 3, 4) for n in range(1, 9))
PRIMARY_TEETH = frozenset(q * 10 + n for q in (5, 6, 7, 8) for n in range(1, 6))
ALL_TEETH = PERMANENT_TEETH | PRIMARY_TEETH
