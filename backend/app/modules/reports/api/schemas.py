from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel

from app.modules.reports.domain.entities import (
    AppointmentsReport,
    IncomeReport,
    PatientsReport,
    ReportPeriod,
)


class PeriodOut(BaseModel):
    start: date
    end: date
    timezone: str

    @classmethod
    def build(cls, period: ReportPeriod) -> "PeriodOut":
        return cls(start=period.start, end=period.end, timezone=period.timezone)


class DentistRow(BaseModel):
    dentist_id: UUID
    dentist_name: str
    total: int
    attended: int
    no_show: int


class AppointmentDay(BaseModel):
    date: date
    total: int
    attended: int
    no_show: int


class ReasonRow(BaseModel):
    reason: str
    count: int


class AppointmentsReportOut(BaseModel):
    period: PeriodOut
    total: int
    by_status: dict[str, int]
    no_show_rate: Decimal | None
    cancellation_rate: Decimal | None
    by_dentist: list[DentistRow]
    by_day: list[AppointmentDay]
    top_reasons: list[ReasonRow]

    @classmethod
    def build(cls, report: AppointmentsReport) -> "AppointmentsReportOut":
        return cls(
            period=PeriodOut.build(report.period),
            total=report.total,
            by_status=report.by_status,
            no_show_rate=report.no_show_rate,
            cancellation_rate=report.cancellation_rate,
            by_dentist=[DentistRow(**vars(row)) for row in report.by_dentist],
            by_day=[
                AppointmentDay(date=d.day, total=d.total, attended=d.attended, no_show=d.no_show)
                for d in report.by_day
            ],
            top_reasons=[ReasonRow(reason=r, count=n) for r, n in report.top_reasons],
        )


class IncomeDay(BaseModel):
    date: date
    total: Decimal
    count: int


class IncomeReportOut(BaseModel):
    period: PeriodOut
    total: Decimal
    count: int
    average: Decimal | None
    patients_paying: int
    by_method: dict[str, Decimal]
    by_day: list[IncomeDay]
    voided_total: Decimal
    voided_count: int

    @classmethod
    def build(cls, report: IncomeReport) -> "IncomeReportOut":
        return cls(
            period=PeriodOut.build(report.period),
            total=report.total,
            count=report.count,
            average=report.average,
            patients_paying=report.patients_paying,
            by_method=report.by_method,
            by_day=[IncomeDay(date=d.day, total=d.total, count=d.count) for d in report.by_day],
            voided_total=report.voided_total,
            voided_count=report.voided_count,
        )


class PatientsDay(BaseModel):
    date: date
    new_patients: int


class PatientsReportOut(BaseModel):
    period: PeriodOut
    new_patients: int
    active_patients: int
    attended_patients: int
    by_day: list[PatientsDay]

    @classmethod
    def build(cls, report: PatientsReport) -> "PatientsReportOut":
        return cls(
            period=PeriodOut.build(report.period),
            new_patients=report.new_patients,
            active_patients=report.active_patients,
            attended_patients=report.attended_patients,
            by_day=[PatientsDay(date=d, new_patients=n) for d, n in report.by_day],
        )
