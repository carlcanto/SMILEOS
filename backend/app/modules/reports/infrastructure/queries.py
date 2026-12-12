"""Consultas agregadas en SQL para los reportes. Agrupan por día en la zona de la clínica
(``timezone(zona, instante)``) y solo leen."""

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import Date, cast, distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.agenda.infrastructure.orm import AppointmentRecord
from app.modules.finance.infrastructure.orm import PaymentRecord
from app.modules.identity.infrastructure.orm import UserRecord
from app.modules.patients.infrastructure.orm import PatientRecord
from app.modules.reports.domain.entities import (
    APPOINTMENT_STATUSES,
    AppointmentsReport,
    DayCount,
    DayIncome,
    DentistCount,
    IncomeReport,
    PatientsReport,
    ReportPeriod,
)

ZERO = Decimal("0.00")
TOP_REASONS = 10


def _local_day(column: Any, period: ReportPeriod) -> Any:
    return cast(func.timezone(period.timezone, column), Date)


class SqlReportQueries:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def appointments(
        self, period: ReportPeriod, dentist_id: UUID | None
    ) -> AppointmentsReport:
        a = AppointmentRecord
        conditions = [a.starts_at >= period.since, a.starts_at < period.until]
        if dentist_id is not None:
            conditions.append(a.dentist_id == dentist_id)
        attended = func.count().filter(a.status == "atendida")
        no_show = func.count().filter(a.status == "no_asistio")
        counted = a.status != "reprogramada"

        statuses = await self._session.execute(
            select(a.status, func.count()).where(*conditions).group_by(a.status)
        )
        by_status = dict.fromkeys(APPOINTMENT_STATUSES, 0)
        by_status.update({status: int(n) for status, n in statuses.all()})

        dentists = await self._session.execute(
            select(
                a.dentist_id,
                UserRecord.full_name,
                func.count().filter(counted),
                attended,
                no_show,
            )
            .join(UserRecord, UserRecord.id == a.dentist_id)
            .where(*conditions)
            .group_by(a.dentist_id, UserRecord.full_name)
            .order_by(func.count().filter(counted).desc(), UserRecord.full_name)
        )
        by_dentist = [
            DentistCount(dentist, name, int(total), int(ok), int(missed))
            for dentist, name, total, ok, missed in dentists.all()
        ]

        day = _local_day(a.starts_at, period)
        days = await self._session.execute(
            select(day, func.count().filter(counted), attended, no_show)
            .where(*conditions)
            .group_by(day)
        )
        found = {d: (int(t), int(ok), int(m)) for d, t, ok, m in days.all()}
        by_day = [DayCount(d, *found.get(d, (0, 0, 0))) for d in period.days]

        reason = func.unnest(a.reasons).column_valued("reason")
        reasons = await self._session.execute(
            select(reason, func.count())
            .select_from(a)
            .where(*conditions, counted)
            .group_by(reason)
            .order_by(func.count().desc(), reason)
            .limit(TOP_REASONS)
        )
        top = [(str(r), int(n)) for r, n in reasons.all()]
        return AppointmentsReport(period, by_status, by_dentist, by_day, top)

    async def income(self, period: ReportPeriod) -> IncomeReport:
        p = PaymentRecord
        conditions = [p.received_at >= period.since, p.received_at < period.until]
        valid = p.voided_at.is_(None)

        totals = (
            await self._session.execute(
                select(
                    func.coalesce(func.sum(p.amount).filter(valid), ZERO),
                    func.count().filter(valid),
                    func.coalesce(func.sum(p.amount).filter(~valid), ZERO),
                    func.count().filter(~valid),
                    func.count(distinct(p.patient_id)).filter(valid),
                ).where(*conditions)
            )
        ).one()
        methods = await self._session.execute(
            select(p.method, func.sum(p.amount))
            .where(*conditions, valid)
            .group_by(p.method)
            .order_by(p.method)
        )
        day = _local_day(p.received_at, period)
        days = await self._session.execute(
            select(day, func.sum(p.amount), func.count()).where(*conditions, valid).group_by(day)
        )
        found: dict[date, tuple[Decimal, int]] = {
            d: (Decimal(total), int(n)) for d, total, n in days.all()
        }
        return IncomeReport(
            period=period,
            total=Decimal(totals[0]),
            count=int(totals[1]),
            by_method={m: Decimal(total) for m, total in methods.all()},
            by_day=[DayIncome(d, *found.get(d, (ZERO, 0))) for d in period.days],
            voided_total=Decimal(totals[2]),
            voided_count=int(totals[3]),
            patients_paying=int(totals[4]),
        )

    async def patients(self, period: ReportPeriod) -> PatientsReport:
        pt = PatientRecord
        alive = pt.deleted_at.is_(None)
        in_period = [pt.created_at >= period.since, pt.created_at < period.until]
        counts = (
            await self._session.execute(
                select(
                    func.count().filter(*in_period),
                    func.count(),
                ).where(alive)
            )
        ).one()
        a = AppointmentRecord
        attended = await self._session.scalar(
            select(func.count(distinct(a.patient_id))).where(
                a.starts_at >= period.since,
                a.starts_at < period.until,
                a.status == "atendida",
            )
        )
        day = _local_day(pt.created_at, period)
        days = await self._session.execute(
            select(day, func.count()).where(alive, *in_period).group_by(day)
        )
        found = {d: int(n) for d, n in days.all()}
        return PatientsReport(
            period=period,
            new_patients=int(counts[0]),
            active_patients=int(counts[1]),
            attended_patients=int(attended or 0),
            by_day=[(d, found.get(d, 0)) for d in period.days],
        )
