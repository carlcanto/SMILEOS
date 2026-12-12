"""Reportes del consultorio: periodos y resultados. Solo lectura sobre los demás módulos."""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from app.shared.domain import DomainError

MAX_DAYS = 366
APPOINTMENT_STATUSES = (
    "pendiente",
    "confirmada",
    "atendida",
    "no_asistio",
    "cancelada",
    "reprogramada",
)


@dataclass(frozen=True)
class ReportPeriod:
    """Días completos en la zona de la clínica, ambos incluidos."""

    start: date
    end: date
    timezone: str

    def __post_init__(self) -> None:
        if self.end < self.start:
            raise DomainError(
                "invalid_period", "La fecha final no puede ser anterior a la inicial."
            )
        if (self.end - self.start).days + 1 > MAX_DAYS:
            raise DomainError("invalid_period", f"El periodo no puede pasar de {MAX_DAYS} días.")

    @property
    def since(self) -> datetime:
        return datetime.combine(self.start, time(), ZoneInfo(self.timezone)).astimezone(UTC)

    @property
    def until(self) -> datetime:
        next_day = self.end + timedelta(days=1)
        return datetime.combine(next_day, time(), ZoneInfo(self.timezone)).astimezone(UTC)

    @property
    def days(self) -> list[date]:
        return [self.start + timedelta(days=n) for n in range((self.end - self.start).days + 1)]


def rate(part: int, whole: int) -> Decimal | None:
    """Porcentaje con un decimal, o ``None`` si no hay base."""
    if whole == 0:
        return None
    return (Decimal(part) * 100 / Decimal(whole)).quantize(Decimal("0.1"))


@dataclass(frozen=True)
class DayCount:
    day: date
    total: int
    attended: int
    no_show: int


@dataclass(frozen=True)
class DentistCount:
    dentist_id: UUID
    dentist_name: str
    total: int
    attended: int
    no_show: int


@dataclass(frozen=True)
class AppointmentsReport:
    period: ReportPeriod
    by_status: dict[str, int]
    by_dentist: list[DentistCount]
    by_day: list[DayCount]
    top_reasons: list[tuple[str, int]]

    @property
    def total(self) -> int:
        """Citas del periodo sin contar las reprogramadas (la cita nueva ya cuenta)."""
        return sum(n for status, n in self.by_status.items() if status != "reprogramada")

    @property
    def no_show_rate(self) -> Decimal | None:
        """Inasistencias sobre las citas que llegaron a su hora (atendidas + no asistió)."""
        attended = self.by_status.get("atendida", 0)
        no_show = self.by_status.get("no_asistio", 0)
        return rate(no_show, attended + no_show)

    @property
    def cancellation_rate(self) -> Decimal | None:
        return rate(self.by_status.get("cancelada", 0), self.total)


@dataclass(frozen=True)
class DayIncome:
    day: date
    total: Decimal
    count: int


@dataclass(frozen=True)
class IncomeReport:
    period: ReportPeriod
    total: Decimal
    count: int
    by_method: dict[str, Decimal]
    by_day: list[DayIncome]
    voided_total: Decimal
    voided_count: int
    patients_paying: int

    @property
    def average(self) -> Decimal | None:
        if self.count == 0:
            return None
        return (self.total / self.count).quantize(Decimal("0.01"))


@dataclass(frozen=True)
class PatientsReport:
    period: ReportPeriod
    new_patients: int
    active_patients: int
    attended_patients: int
    by_day: list[tuple[date, int]] = field(default_factory=list)
