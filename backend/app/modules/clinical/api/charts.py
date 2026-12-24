"""Formato del odontograma y del periodontograma.

La API valida cada versión antes de guardarla: los dientes en notación FDI, los hallazgos y
las condiciones de superficie de una lista cerrada, y los valores periodontales en rangos
clínicos. Así el JSON que se guarda siempre se puede volver a dibujar sin perder símbolos.
"""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.clinical.domain.entities import PERMANENT_TEETH, PRIMARY_TEETH
from app.shared.schemas import OptText500


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- odontograma


class ToothFinding(StrEnum):
    """Hallazgos que afectan al diente completo."""

    AUSENTE = "ausente"
    EXTRAIDO = "extraido"
    EXTRACCION_INDICADA = "extraccion_indicada"
    IMPLANTE = "implante"
    CORONA = "corona"
    CORONA_INDICADA = "corona_indicada"
    ENDODONCIA = "endodoncia"
    ENDODONCIA_INDICADA = "endodoncia_indicada"
    PROTESIS_FIJA = "protesis_fija"
    PROTESIS_REMOVIBLE = "protesis_removible"
    FRACTURADO = "fracturado"
    EN_ERUPCION = "en_erupcion"
    RETENIDO = "retenido"
    MOVILIDAD = "movilidad"


class Surface(StrEnum):
    """Caras del diente: oclusal o incisal, mesial, distal, vestibular y lingual o
    palatina."""

    O = "O"  # noqa: E741
    M = "M"
    D = "D"
    V = "V"
    L = "L"


class SurfaceCondition(StrEnum):
    CARIES = "caries"
    OBTURACION_RESINA = "obturacion_resina"
    OBTURACION_AMALGAMA = "obturacion_amalgama"
    OBTURACION_IONOMERO = "obturacion_ionomero"
    OBTURACION_TEMPORAL = "obturacion_temporal"
    SELLANTE = "sellante"
    SELLANTE_INDICADO = "sellante_indicado"
    FRACTURA = "fractura"
    DESGASTE = "desgaste"


class ToothRecord(_Strict):
    tooth: int
    findings: Annotated[list[ToothFinding], Field(max_length=8)] = []
    surfaces: dict[Surface, SurfaceCondition] = {}
    note: OptText500 = None

    @model_validator(mode="after")
    def _check(self) -> "ToothRecord":
        if len(set(self.findings)) != len(self.findings):
            raise ValueError("Hay hallazgos repetidos en el diente.")
        return self


DENTITION_TEETH = {
    "permanente": PERMANENT_TEETH,
    "temporal": PRIMARY_TEETH,
    "mixta": PERMANENT_TEETH | PRIMARY_TEETH,
}


class OdontogramData(_Strict):
    dentition: Literal["permanente", "temporal", "mixta"] = "permanente"
    teeth: Annotated[list[ToothRecord], Field(max_length=52)] = []

    @model_validator(mode="after")
    def _check(self) -> "OdontogramData":
        numbers = [t.tooth for t in self.teeth]
        if len(set(numbers)) != len(numbers):
            raise ValueError("Hay dientes repetidos.")
        if not set(numbers) <= DENTITION_TEETH[self.dentition]:
            raise ValueError("Hay dientes que no corresponden a la dentición (notación FDI).")
        return self


# ---------------------------------------------------------------- periodontograma

Depth = Annotated[int, Field(ge=0, le=20)] | None
Margin = Annotated[int, Field(ge=-10, le=10)] | None
SixDepths = Annotated[list[Depth], Field(min_length=6, max_length=6)]
SixMargins = Annotated[list[Margin], Field(min_length=6, max_length=6)]
SixFlags = Annotated[list[bool], Field(min_length=6, max_length=6)]


class PerioTooth(_Strict):
    """Seis sitios por diente: tres vestibulares (distal, medio, mesial) y tres linguales
    o palatinos, en ese orden. Profundidad y margen gingival en milímetros."""

    tooth: int
    missing: bool = False
    probing_depth: SixDepths = [None] * 6
    gingival_margin: SixMargins = [None] * 6
    bleeding: SixFlags = [False] * 6
    suppuration: SixFlags = [False] * 6
    plaque: SixFlags = [False] * 6
    mobility: Annotated[int, Field(ge=0, le=3)] | None = None
    furcation: Annotated[int, Field(ge=0, le=3)] | None = None


class PeriodontogramData(_Strict):
    teeth: Annotated[list[PerioTooth], Field(max_length=32)] = []

    @model_validator(mode="after")
    def _check(self) -> "PeriodontogramData":
        numbers = [t.tooth for t in self.teeth]
        if len(set(numbers)) != len(numbers):
            raise ValueError("Hay dientes repetidos.")
        if not set(numbers) <= PERMANENT_TEETH:
            raise ValueError("El periodontograma usa dientes permanentes en notación FDI.")
        return self


class PerioSummary(BaseModel):
    sites_measured: int
    sites_4mm_or_more: int
    sites_6mm_or_more: int
    bleeding_percent: float
    plaque_percent: float


def perio_summary(data: PeriodontogramData) -> PerioSummary:
    """Resumen de los sitios medidos en dientes presentes."""
    present = [t for t in data.teeth if not t.missing]
    depths = [d for t in present for d in t.probing_depth if d is not None]
    sites = len(present) * 6

    def percent(count: int) -> float:
        return round(count * 100 / sites, 1) if sites else 0.0

    return PerioSummary(
        sites_measured=len(depths),
        sites_4mm_or_more=sum(1 for d in depths if d >= 4),
        sites_6mm_or_more=sum(1 for d in depths if d >= 6),
        bleeding_percent=percent(sum(sum(t.bleeding) for t in present)),
        plaque_percent=percent(sum(sum(t.plaque) for t in present)),
    )
