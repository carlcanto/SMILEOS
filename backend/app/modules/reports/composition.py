from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.reports.application.ports import ReportQueries
from app.modules.reports.infrastructure.queries import SqlReportQueries


def make_queries(session: AsyncSession) -> ReportQueries:
    return SqlReportQueries(session)
