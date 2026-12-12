"""API de finanzas: cobros, comprobantes, estado de cuenta y cierres de caja.

Permisos [POR CONFIRMAR, D-34]: el personal clínico (admin, odontólogo y recepción)
cobra y consulta; recepción y admin cierran la caja; solo admin anula cobros. `soporte`
no entra.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import AwareDatetime

from app.modules.finance.api.schemas import (
    AccountOut,
    CloseCashIn,
    ClosureOut,
    PaymentIn,
    PaymentOut,
    TotalsOut,
    VoidIn,
)
from app.modules.finance.application.use_cases import PaymentInput
from app.modules.finance.composition import Finance
from app.modules.finance.domain.entities import PaymentMethod
from app.modules.identity.api.dependencies import (
    AdminUser,
    ClinicalStaff,
    ContextDep,
    SessionDep,
    require_roles,
)
from app.modules.identity.domain.entities import Role, User

router = APIRouter(prefix="/api/v1", tags=["finanzas"])

FrontDesk = Annotated[User, Depends(require_roles(Role.ADMIN, Role.RECEPCION))]
IdempotencyKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=8,
        max_length=100,
        pattern=r"^[A-Za-z0-9_.:\-]+$",
        description="Identificador único de este cobro (por ejemplo un UUID generado al "
        "abrir el formulario). Repetir la petición con la misma clave no cobra dos veces.",
    ),
]


def get_finance(request: Request, session: SessionDep) -> Finance:
    return Finance(session, request.app.state.settings)


FinanceDep = Annotated[Finance, Depends(get_finance)]


@router.post("/payments", summary="Registrar un pago", status_code=201)
async def register_payment(
    body: PaymentIn,
    key: IdempotencyKey,
    user: ClinicalStaff,
    finance: FinanceDep,
    ctx: ContextDep,
    response: Response,
) -> PaymentOut:
    """Registra un cobro y le asigna número de comprobante. Si la misma
    ``Idempotency-Key`` ya se usó con los mismos datos, devuelve ese cobro (200)."""
    result = await finance.register().execute(
        user.id,
        PaymentInput(
            patient_id=body.patient_id,
            amount=body.amount,
            method=body.method,
            concept=body.concept,
            idempotency_key=key,
            reference=body.reference,
            notes=body.notes,
            appointment_id=body.appointment_id,
            plan_item_id=body.plan_item_id,
        ),
        ctx,
    )
    if result.replayed:
        response.status_code = 200
        response.headers["Idempotent-Replayed"] = "true"
    return PaymentOut.build(result.payment)


@router.get("/payments", summary="Listar pagos")
async def list_payments(
    _: ClinicalStaff,
    finance: FinanceDep,
    start: Annotated[AwareDatetime | None, Query(alias="from")] = None,
    end: Annotated[AwareDatetime | None, Query(alias="to")] = None,
    method: PaymentMethod | None = None,
    include_voided: bool = True,
) -> list[PaymentOut]:
    """Cobros por fecha de cobro en [from, to), del más antiguo al más reciente."""
    payments = await finance.list().execute(
        start=start, end=end, method=method, include_voided=include_voided
    )
    return [PaymentOut.build(p) for p in payments]


@router.get("/patients/{patient_id}/payments", summary="Listar los pagos de un paciente")
async def list_patient_payments(
    patient_id: UUID, _: ClinicalStaff, finance: FinanceDep, include_voided: bool = True
) -> list[PaymentOut]:
    payments = await finance.list().execute(patient_id=patient_id, include_voided=include_voided)
    return [PaymentOut.build(p) for p in payments]


@router.get(
    "/patients/{patient_id}/account", summary="Consultar el estado de cuenta de un paciente"
)
async def patient_account(patient_id: UUID, _: ClinicalStaff, finance: FinanceDep) -> AccountOut:
    """Realizado del plan de tratamiento frente a lo pagado (D-33)."""
    return AccountOut.build(await finance.account().execute(patient_id))


@router.get("/payments/{payment_id}", summary="Consultar un pago")
async def get_payment(payment_id: UUID, _: ClinicalStaff, finance: FinanceDep) -> PaymentOut:
    return PaymentOut.build(await finance.get().execute(payment_id))


@router.get("/payments/{payment_id}/receipt", summary="Descargar el comprobante de un pago")
async def payment_receipt(payment_id: UUID, _: ClinicalStaff, finance: FinanceDep) -> Response:
    """Comprobante en PDF. Un cobro anulado sale marcado como ANULADO."""
    payment, pdf = await finance.receipt().execute(payment_id)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{payment.receipt_code}.pdf"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/payments/{payment_id}/void", summary="Anular un pago")
async def void_payment(
    payment_id: UUID, body: VoidIn, user: AdminUser, finance: FinanceDep, ctx: ContextDep
) -> PaymentOut:
    """Anula un cobro que todavía no entró en un cierre de caja. El número no se reusa."""
    return PaymentOut.build(await finance.void().execute(user.id, payment_id, body.reason, ctx))


@router.get("/cash-closures/preview", summary="Ver el cierre de caja antes de registrarlo")
async def preview_closure(_: FrontDesk, finance: FinanceDep) -> TotalsOut:
    """Totales de los cobros que entrarían al cierre si se cerrara ahora."""
    return TotalsOut.build(await finance.preview().execute())


@router.post("/cash-closures", summary="Registrar un cierre de caja", status_code=201)
async def close_cash(
    body: CloseCashIn, user: FrontDesk, finance: FinanceDep, ctx: ContextDep
) -> ClosureOut:
    """Cierra la caja con todos los cobros abiertos hasta este momento."""
    closure = await finance.close().execute(user.id, body.counted_cash, body.notes, ctx)
    return ClosureOut.from_closure(closure)


@router.get("/cash-closures", summary="Listar cierres de caja")
async def list_closures(
    _: FrontDesk,
    finance: FinanceDep,
    start: Annotated[AwareDatetime | None, Query(alias="from")] = None,
    end: Annotated[AwareDatetime | None, Query(alias="to")] = None,
) -> list[ClosureOut]:
    return [
        ClosureOut.from_closure(c) for c in await finance.closures().execute(start=start, end=end)
    ]


@router.get("/cash-closures/{closure_id}", summary="Consultar un cierre de caja")
async def get_closure(closure_id: UUID, _: FrontDesk, finance: FinanceDep) -> ClosureOut:
    closure, payments = await finance.closure().execute(closure_id)
    return ClosureOut.from_closure(closure, payments)
