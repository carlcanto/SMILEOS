from typing import Protocol
from uuid import UUID

from app.modules.reports.domain.entities import (
    AppointmentsReport,
    IncomeReport,
    PatientsReport,
    ReportPeriod,
)


class ReportQueries(Protocol):
    async def appointments(
        self, period: ReportPeriod, dentist_id: UUID | None
    ) -> AppointmentsReport: ...

    async def income(self, period: ReportPeriod) -> IncomeReport: ...

    async def patients(self, period: ReportPeriod) -> PatientsReport: ...
