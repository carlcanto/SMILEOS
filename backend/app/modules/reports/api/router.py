"""Reportes del consultorio (S8): citas, ingresos y pacientes de un periodo.

Permisos [POR CONFIRMAR, D-44]: los reportes de citas y de pacientes los ven `admin` y
`odontologo`; el de ingresos, solo `admin`. Los periodos son días completos en la zona de
la clínica (`CLINIC_TIMEZONE`), ambos incluidos, hasta 366 días. Sin fechas: del día 1 del
mes en curso a hoy.
"""

from datetime import date, datetime
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request

from app.modules.identity.api.dependencies import AdminUser, DentistOrAdmin, SessionDep
from app.modules.reports.api.schemas import (
    AppointmentsReportOut,
    IncomeReportOut,
    PatientsReportOut,
)
from app.modules.reports.application.ports import ReportQueries
from app.modules.reports.composition import make_queries
from app.modules.reports.domain.entities import ReportPeriod
from app.shared.config import Settings

router = APIRouter(prefix="/api/v1/reports", tags=["reportes"])


def get_period(
    request: Request,
    start: Annotated[date | None, Query(alias="from")] = None,
    end: Annotated[date | None, Query(alias="to")] = None,
) -> ReportPeriod:
    settings: Settings = request.app.state.settings
    today = datetime.now(ZoneInfo(settings.clinic_timezone)).date()
    return ReportPeriod(
        start=start or (end or today).replace(day=1),
        end=end or today,
        timezone=settings.clinic_timezone,
    )


def get_queries(session: SessionDep) -> ReportQueries:
    return make_queries(session)


PeriodDep = Annotated[ReportPeriod, Depends(get_period)]
QueriesDep = Annotated[ReportQueries, Depends(get_queries)]


@router.get("/appointments", summary="Reporte de citas")
async def appointments_report(
    _: DentistOrAdmin,
    period: PeriodDep,
    queries: QueriesDep,
    dentist_id: UUID | None = None,
) -> AppointmentsReportOut:
    """Citas por estado, por odontólogo y por día; tasa de inasistencia y motivos más
    frecuentes. Las reprogramadas no suman al total (la cita nueva ya cuenta)."""
    return AppointmentsReportOut.build(await queries.appointments(period, dentist_id))


@router.get("/income", summary="Reporte de ingresos")
async def income_report(_: AdminUser, period: PeriodDep, queries: QueriesDep) -> IncomeReportOut:
    """Lo cobrado en el periodo (sin anulados), por forma de pago y por día."""
    return IncomeReportOut.build(await queries.income(period))


@router.get("/patients", summary="Reporte de pacientes")
async def patients_report(
    _: DentistOrAdmin, period: PeriodDep, queries: QueriesDep
) -> PatientsReportOut:
    """Pacientes nuevos del periodo, activos en total y atendidos en el periodo."""
    return PatientsReportOut.build(await queries.patients(period))
