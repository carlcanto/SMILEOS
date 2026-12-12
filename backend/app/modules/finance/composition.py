"""Raíz de composición de finanzas."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.infrastructure.recorder import SqlAuditRecorder
from app.modules.finance.application.use_cases import (
    CloseCash,
    FinanceDeps,
    GetAccount,
    GetClosure,
    GetPayment,
    ListClosures,
    ListPayments,
    PreviewClosure,
    RegisterPayment,
    RenderReceipt,
    VoidPayment,
)
from app.modules.finance.infrastructure.receipt_pdf import ClinicHeader, PdfReceiptRenderer
from app.modules.finance.infrastructure.repositories import (
    SqlClosureRepository,
    SqlOwnership,
    SqlPaymentRepository,
)
from app.modules.patients.composition import make_ensure_patient
from app.shared.config import Settings
from app.shared.infrastructure import SqlUnitOfWork, SystemClock

_CLOCK = SystemClock()


def make_renderer(settings: Settings) -> PdfReceiptRenderer:
    return PdfReceiptRenderer(
        ClinicHeader(
            name=settings.clinic_name,
            tax_id=settings.clinic_tax_id,
            address=settings.clinic_address,
            phone=settings.clinic_phone,
        ),
        settings.clinic_timezone,
    )


class Finance:
    """Fábrica de los casos de uso de una petición."""

    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._deps = FinanceDeps(
            payments=SqlPaymentRepository(session),
            closures=SqlClosureRepository(session),
            patients=make_ensure_patient(session),
            ownership=SqlOwnership(session),
            renderer=make_renderer(settings),
            audit=SqlAuditRecorder(session),
            uow=SqlUnitOfWork(session),
            clock=_CLOCK,
        )

    def register(self) -> RegisterPayment:
        return RegisterPayment(self._deps)

    def get(self) -> GetPayment:
        return GetPayment(self._deps)

    def list(self) -> ListPayments:
        return ListPayments(self._deps)

    def void(self) -> VoidPayment:
        return VoidPayment(self._deps)

    def receipt(self) -> RenderReceipt:
        return RenderReceipt(self._deps)

    def account(self) -> GetAccount:
        return GetAccount(self._deps)

    def preview(self) -> PreviewClosure:
        return PreviewClosure(self._deps)

    def close(self) -> CloseCash:
        return CloseCash(self._deps)

    def closure(self) -> GetClosure:
        return GetClosure(self._deps)

    def closures(self) -> ListClosures:
        return ListClosures(self._deps)
