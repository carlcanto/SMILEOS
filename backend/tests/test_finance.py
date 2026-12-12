import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.modules.finance.application.use_cases import PaymentInput
from app.modules.finance.composition import Finance, make_renderer
from app.modules.finance.domain.entities import (
    Account,
    CashClosure,
    Payment,
    PaymentMethod,
    ReceiptView,
    receipt_code,
    summarize,
)
from app.modules.finance.infrastructure.receipt_pdf import money
from app.modules.identity.domain.entities import Role
from app.shared.config import Settings
from app.shared.db import create_engine, create_session_factory
from app.shared.domain import DomainError, RequestContext
from tests.conftest import (
    TEST_DATABASE_URL,
    UserFactory,
    bearer,
    login,
    requires_database,
    run_sql,
)

API = "/api/v1"
NOW = datetime(2026, 12, 11, 15, 0, tzinfo=UTC)


def error_code(response: Any) -> str:
    code: str = response.json()["error"]["code"]
    return code


def make_payment(
    amount: str, method: PaymentMethod, *, voided: bool = False, minutes: int = 0
) -> Payment:
    return Payment(
        id=uuid4(),
        patient_id=uuid4(),
        amount=Decimal(amount),
        method=method,
        concept="Consulta",
        idempotency_key=uuid4().hex,
        received_by=uuid4(),
        received_at=NOW + timedelta(minutes=minutes),
        receipt_number=7,
        voided_at=NOW if voided else None,
        voided_by=uuid4() if voided else None,
        void_reason="Error" if voided else None,
    )


# ---------------------------------------------------------------- unidades


def test_resumen_excluye_anulados_y_separa_por_forma_de_pago() -> None:
    totals = summarize(
        [
            make_payment("40.00", PaymentMethod.EFECTIVO),
            make_payment("25.50", PaymentMethod.YAPPY, minutes=5),
            make_payment("10.00", PaymentMethod.EFECTIVO, minutes=10),
            make_payment("99.00", PaymentMethod.EFECTIVO, voided=True, minutes=20),
        ]
    )
    assert totals.payments_count == 3 and totals.voided_count == 1
    assert totals.total == Decimal("75.50")
    assert totals.by_method == {"efectivo": Decimal("50.00"), "yappy": Decimal("25.50")}
    assert list(totals.by_method) == ["efectivo", "yappy"]
    assert totals.expected_cash == Decimal("50.00")
    assert totals.period_start == NOW and totals.period_end == NOW + timedelta(minutes=20)
    empty = summarize([])
    assert empty.total == Decimal("0") and empty.period_start is None


def test_cierre_calcula_la_diferencia_de_efectivo() -> None:
    totals = summarize([make_payment("50.00", PaymentMethod.EFECTIVO)])
    closure = CashClosure(id=uuid4(), closed_by=uuid4(), closed_at=NOW, counted_cash=Decimal("45"))
    closure.apply(totals)
    assert closure.difference == Decimal("-5.00")
    without_count = CashClosure(id=uuid4(), closed_by=uuid4(), closed_at=NOW)
    without_count.apply(totals)
    assert without_count.difference is None


def test_saldo_y_formatos() -> None:
    account = Account(uuid4(), Decimal("150"), Decimal("100"), Decimal("120"))
    assert account.balance == Decimal("-20")  # saldo a favor del paciente
    assert receipt_code(42) == "R-000042"
    assert money(Decimal("1234.5")) == "B/. 1,234.50"


def test_comprobante_pdf_con_caracteres_raros_y_anulado() -> None:
    settings = Settings(
        database_url="postgresql+asyncpg://u:p@localhost/db",
        jwt_secret="x" * 40,
        clinic_name="Clínica Ñandú",
        clinic_tax_id="155-1-2026 DV 1",
        clinic_address="Calle 50, Panamá",
        clinic_phone="200-0000",
    )
    payment = make_payment("35.00", PaymentMethod.TARJETA_CREDITO, voided=True)
    payment.reference = "Lote 77"
    pdf = make_renderer(settings).render(
        ReceiptView(
            payment=payment,
            patient_name="Zoë 李 Pérez",
            patient_cedula="8-1-1",
            received_by_name="Recepción",
        )
    )
    assert pdf.startswith(b"%PDF")
    assert b"Comprobante de pago R-000007" in pdf
    assert b"ANULADO" in pdf and b"Lote 77" in pdf and b"RUC 155-1-2026" in pdf


def test_comprobante_pdf_cambia_comillas_y_guiones_de_telefono() -> None:
    settings = Settings(database_url="postgresql+asyncpg://u:p@localhost/db", jwt_secret="x" * 40)
    payment = make_payment("20.00", PaymentMethod.EFECTIVO)
    payment.concept = "Limpieza \u2014 2.\u00aa sesi\u00f3n \u201cprofunda\u201d\u2026"
    pdf = make_renderer(settings).render(
        ReceiptView(
            payment=payment,
            patient_name="Mar\u00eda O\u2019Neil",
            patient_cedula="8-1-1",
            received_by_name="Recepci\u00f3n",
        )
    )
    assert "O'Neil".encode("latin-1") in pdf
    assert 'Limpieza - 2.\u00aa sesi\u00f3n "profunda"...'.encode("latin-1") in pdf
    assert b"O?Neil" not in pdf


def test_comprobante_pdf_parte_los_textos_largos_sin_salirse() -> None:
    nombre = "Clínica Odontológica Sonrisa Brillante del Interior de Panamá S.A."
    direccion = (
        "Vía España, Edificio Plaza Comercial, local 14, planta baja, frente al parque "
        "Urracá, corregimiento de Bella Vista, Ciudad de Panamá"
    )
    settings = Settings(
        database_url="postgresql+asyncpg://u:p@localhost/db",
        jwt_secret="x" * 40,
        clinic_name=nombre,
        clinic_address=direccion,
    )
    payment = make_payment("35.00", PaymentMethod.EFECTIVO, voided=True)
    payment.concept = "Ortodoncia fase 1 con brackets y controles mensuales " * 5
    payment.reference = "R" * 120
    pdf = make_renderer(settings).render(
        ReceiptView(
            payment=payment,
            patient_name="María José Núñez " + "Apellido" * 8,
            patient_cedula="8-888-8888",
            received_by_name="Dra. Ana Batista Castillo",
        )
    )
    # El nombre y la dirección ya no van en una sola línea que se sale de la hoja.
    assert nombre.encode("latin-1") not in pdf
    assert direccion.encode("latin-1") not in pdf
    assert "Clínica Odontológica".encode("latin-1") in pdf
    assert b"No es una factura fiscal" in pdf


# ---------------------------------------------------------------- API


@dataclass
class Caja:
    client: TestClient
    admin: dict[str, str]
    dentist: dict[str, str]
    reception: dict[str, str]
    admin_id: UUID
    patient_id: str

    def pay(
        self,
        amount: str = "40.00",
        *,
        key: str | None = None,
        who: dict[str, str] | None = None,
        **extra: Any,
    ) -> Any:
        body = {
            "patient_id": self.patient_id,
            "amount": amount,
            "method": "efectivo",
            "concept": "Limpieza dental",
            **extra,
        }
        headers = {**(who or self.reception), "Idempotency-Key": key or uuid4().hex}
        return self.client.post(f"{API}/payments", json=body, headers=headers)

    def get(self, path: str, who: dict[str, str] | None = None) -> Any:
        return self.client.get(f"{API}{path}", headers=who or self.reception)

    def post(self, path: str, body: dict[str, Any], who: dict[str, str] | None = None) -> Any:
        return self.client.post(f"{API}{path}", json=body, headers=who or self.reception)

    def new_patient(self, cedula: str) -> str:
        response = self.post(
            "/patients",
            {
                "cedula": cedula,
                "first_name": "Ana",
                "last_name": "Ríos",
                "birth_date": "1985-01-01",
            },
        )
        assert response.status_code == 201, response.text
        patient_id: str = response.json()["patient"]["id"]
        return patient_id


@pytest.fixture
def caja(client: TestClient, make_user: UserFactory) -> Caja:
    admin_user = make_user()
    admin = bearer(login(client))
    make_user("recepcion@example.com", roles=(Role.RECEPCION,), full_name="Rosa Recepción")
    reception = bearer(login(client, "recepcion@example.com"))
    make_user("doctora@example.com", roles=(Role.ODONTOLOGO,))
    response = client.post(
        f"{API}/patients",
        json={
            "cedula": "8-123-456",
            "first_name": "José",
            "last_name": "Pérez",
            "birth_date": "1990-05-12",
        },
        headers=reception,
    )
    assert response.status_code == 201, response.text
    return Caja(
        client=client,
        admin=admin,
        dentist=bearer(login(client, "doctora@example.com")),
        reception=reception,
        admin_id=admin_user.id,
        patient_id=response.json()["patient"]["id"],
    )


@requires_database
def test_cobro_idempotente(caja: Caja) -> None:
    first = caja.pay(key="cobro-0001", reference="Caja 1")
    assert first.status_code == 201, first.text
    payment = first.json()
    assert payment["receipt_code"] == "R-000001" and payment["amount"] == "40.00"
    assert payment["receipt_url"] == f"/api/v1/payments/{payment['id']}/receipt"

    again = caja.pay(key="cobro-0001", reference="Caja 1")
    assert again.status_code == 200 and again.json()["id"] == payment["id"]
    assert again.headers["Idempotent-Replayed"] == "true"

    different = caja.pay("41.00", key="cobro-0001", reference="Caja 1")
    assert different.status_code == 422 and error_code(different) == "idempotency_key_reused"
    assert run_sql("SELECT count(*) FROM payments") == [(1,)]

    # Cada cobro nuevo recibe el número siguiente.
    assert caja.pay(key="cobro-0002").json()["receipt_code"] == "R-000002"

    audit = run_sql("SELECT entity_id, details FROM audit_log WHERE action = 'payment_registered'")
    assert len(audit) == 2
    assert set(audit[0][1]) == {"patient_id", "receipt_number", "method"}
    assert "amount" not in str(audit) and "Limpieza" not in str(audit)


@requires_database
def test_cobro_rechaza_datos_invalidos_sin_mostrarlos(caja: Caja) -> None:
    missing_key = caja.client.post(
        f"{API}/payments",
        json={"patient_id": caja.patient_id, "amount": "10", "method": "efectivo", "concept": "X"},
        headers=caja.reception,
    )
    assert missing_key.status_code == 422
    for amount in ("0", "-5", "10.555", "123456789.00"):
        response = caja.pay(amount)
        assert response.status_code == 422, amount
        assert all("input" not in d for d in response.json()["error"]["details"])
    assert caja.pay(key="corta").status_code == 422
    assert caja.pay(key="con espacio 123").status_code == 422
    assert caja.pay(method="bitcoin").status_code == 422
    assert caja.pay(concept="  ").status_code == 422
    missing = caja.pay(patient_id=str(uuid4()))
    assert missing.status_code == 404 and error_code(missing) == "patient_not_found"
    assert caja.pay(appointment_id=str(uuid4())).status_code == 404
    assert error_code(caja.pay(plan_item_id=str(uuid4()))) == "plan_item_not_found"
    assert run_sql("SELECT count(*) FROM payments") == [(0,)]


@requires_database
def test_cobro_ligado_al_plan_y_estado_de_cuenta(caja: Caja) -> None:
    plan = caja.post(
        f"/clinical/patients/{caja.patient_id}/plans",
        {
            "title": "Plan 2026",
            "items": [
                {
                    "phase": "1",
                    "description": "Resina",
                    "status": "completado",
                    "estimated_cost": "100",
                },
                {
                    "phase": "1",
                    "description": "Corona",
                    "status": "aprobado",
                    "estimated_cost": "250",
                },
                {"phase": "2", "description": "Blanqueo", "estimated_cost": "300"},
            ],
        },
        caja.dentist,
    )
    assert plan.status_code == 201, plan.text
    item_id = plan.json()["items"][0]["id"]

    other = caja.new_patient("8-999-999")
    mismatch = caja.pay(patient_id=other, plan_item_id=item_id)
    assert mismatch.status_code == 422 and error_code(mismatch) == "plan_item_patient_mismatch"

    linked = caja.pay("60.00", plan_item_id=item_id)
    assert linked.status_code == 201 and linked.json()["plan_item_id"] == item_id
    voided = caja.pay("500.00").json()
    assert (
        caja.post(
            f"/payments/{voided['id']}/void", {"reason": "Monto errado"}, caja.admin
        ).status_code
        == 200
    )

    account = caja.get(f"/patients/{caja.patient_id}/account").json()
    assert account == {
        "patient_id": caja.patient_id,
        "approved_total": "350.00",
        "completed_total": "100.00",
        "paid_total": "60.00",
        "balance": "40.00",
    }
    empty = caja.get(f"/patients/{other}/account").json()
    assert empty["paid_total"] == "0.00" and empty["balance"] == "0.00"
    assert caja.get(f"/patients/{uuid4()}/account").status_code == 404

    listed = caja.get(f"/patients/{caja.patient_id}/payments").json()
    assert [p["receipt_number"] for p in listed] == [1, 2]
    active = caja.get(f"/patients/{caja.patient_id}/payments?include_voided=false").json()
    assert [p["receipt_number"] for p in active] == [1]


@requires_database
def test_fase_propuesta_con_cobro_no_se_elimina(caja: Caja) -> None:
    plan = caja.post(
        f"/clinical/patients/{caja.patient_id}/plans",
        {"title": "Plan", "items": [{"phase": "1", "description": "Blanqueo"}]},
        caja.dentist,
    ).json()
    item_id = plan["items"][0]["id"]
    assert caja.pay("50.00", plan_item_id=item_id).status_code == 201
    response = caja.client.delete(
        f"{API}/clinical/plans/{plan['id']}/items/{item_id}", headers=caja.dentist
    )
    assert response.status_code == 409 and error_code(response) == "plan_item_locked"
    assert run_sql("SELECT count(*) FROM treatment_plan_items") == [(1,)]


@requires_database
def test_comprobante_y_anulacion(caja: Caja) -> None:
    payment = caja.pay("35.00", method="yappy", reference="YP-7781").json()
    receipt = caja.get(f"/payments/{payment['id']}/receipt", caja.dentist)
    assert receipt.status_code == 200
    assert receipt.headers["content-type"] == "application/pdf"
    assert receipt.headers["cache-control"] == "private, no-store"
    assert 'filename="R-000001.pdf"' in receipt.headers["content-disposition"]
    assert b"R-000001" in receipt.content and b"Rosa Recep" in receipt.content
    assert b"ANULADO" not in receipt.content
    assert caja.get(f"/payments/{uuid4()}/receipt").status_code == 404

    url = f"/payments/{payment['id']}/void"
    assert caja.post(url, {"reason": "Duplicado"}, caja.dentist).status_code == 403
    assert caja.post(url, {"reason": ""}, caja.admin).status_code == 422
    voided = caja.post(url, {"reason": "Duplicado"}, caja.admin)
    assert voided.status_code == 200 and voided.json()["void_reason"] == "Duplicado"
    again = caja.post(url, {"reason": "Otra vez"}, caja.admin)
    assert again.status_code == 409 and error_code(again) == "payment_already_voided"
    assert b"ANULADO" in caja.get(f"/payments/{payment['id']}/receipt").content
    assert caja.get(f"/payments/{payment['id']}").json()["voided_by"] == str(caja.admin_id)
    assert caja.get(f"/payments/{uuid4()}").status_code == 404
    assert caja.post(f"/payments/{uuid4()}/void", {"reason": "X"}, caja.admin).status_code == 404

    # El número anulado no se reutiliza.
    assert caja.pay().json()["receipt_code"] == "R-000002"
    assert run_sql("SELECT count(*) FROM audit_log WHERE action = 'payment_voided'") == [(1,)]


@requires_database
def test_cierre_de_caja(caja: Caja) -> None:
    caja.pay("40.00")
    caja.pay("25.00", method="tarjeta_debito")
    caja.pay("10.00")
    to_void = caja.pay("99.00").json()
    caja.post(f"/payments/{to_void['id']}/void", {"reason": "Error"}, caja.admin)

    assert caja.get("/cash-closures/preview", caja.dentist).status_code == 403
    preview = caja.get("/cash-closures/preview").json()
    assert preview["payments_count"] == 3 and preview["voided_count"] == 1
    assert preview["total"] == "75.00" and preview["expected_cash"] == "50.00"
    assert preview["by_method"] == {"efectivo": "50.00", "tarjeta_debito": "25.00"}

    closed = caja.post("/cash-closures", {"counted_cash": "48.00", "notes": "Faltan 2"})
    assert closed.status_code == 201, closed.text
    closure = closed.json()
    assert closure["total"] == "75.00" and closure["difference"] == "-2.00"
    assert closure["payments_count"] == 3 and closure["voided_count"] == 1

    second = caja.post("/cash-closures", {})
    assert second.status_code == 409 and error_code(second) == "nothing_to_close"
    assert run_sql("SELECT count(*) FROM cash_closures") == [(1,)]
    assert caja.get("/cash-closures/preview").json()["payments_count"] == 0

    detail = caja.get(f"/cash-closures/{closure['id']}", caja.admin).json()
    assert [p["receipt_number"] for p in detail["payments"]] == [1, 2, 3, 4]
    assert all(p["cash_closure_id"] == closure["id"] for p in detail["payments"])
    closed_payment = detail["payments"][0]["id"]
    blocked = caja.post(f"/payments/{closed_payment}/void", {"reason": "Tarde"}, caja.admin)
    assert blocked.status_code == 409 and error_code(blocked) == "payment_closed"

    # Un cobro nuevo queda para el próximo cierre.
    caja.pay("15.00")
    next_closure = caja.post("/cash-closures", {}, caja.admin).json()
    assert next_closure["total"] == "15.00" and next_closure["difference"] is None
    listed = caja.get("/cash-closures").json()
    assert [c["id"] for c in listed] == [next_closure["id"], closure["id"]]
    assert listed[0]["payments"] is None
    future = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    assert (
        caja.client.get(
            f"{API}/cash-closures", params={"from": future}, headers=caja.reception
        ).json()
        == []
    )
    assert caja.get(f"/cash-closures/{uuid4()}").status_code == 404
    assert run_sql("SELECT count(*) FROM audit_log WHERE action = 'cash_closed'") == [(2,)]


@requires_database
def test_listado_de_cobros_por_periodo(caja: Caja, make_user: UserFactory) -> None:
    caja.pay("40.00")
    caja.pay("25.00", method="transferencia")
    now = datetime.now(UTC)
    params = {
        "from": (now - timedelta(hours=1)).isoformat(),
        "to": (now + timedelta(hours=1)).isoformat(),
    }
    everything = caja.client.get(f"{API}/payments", params=params, headers=caja.reception)
    assert [p["amount"] for p in everything.json()] == ["40.00", "25.00"]
    transfers = caja.client.get(
        f"{API}/payments", params={**params, "method": "transferencia"}, headers=caja.reception
    )
    assert [p["amount"] for p in transfers.json()] == ["25.00"]
    backwards = caja.client.get(
        f"{API}/payments",
        params={"from": params["to"], "to": params["from"]},
        headers=caja.reception,
    )
    assert backwards.status_code == 422 and error_code(backwards) == "invalid_period"
    assert caja.get("/payments").status_code == 200

    make_user("soporte@example.com", roles=(Role.SOPORTE,))
    support = bearer(login(caja.client, "soporte@example.com"))
    assert caja.get("/payments", support).status_code == 403
    assert caja.pay(who=support).status_code == 403


@requires_database
def test_la_base_impide_borrar_o_cambiar_cobros(caja: Caja) -> None:
    payment_id = caja.pay().json()["id"]
    with pytest.raises(Exception, match="no se modifican"):
        run_sql("UPDATE payments SET amount = 1 WHERE id = :id", id=payment_id)
    with pytest.raises(Exception, match="no se borran"):
        run_sql("DELETE FROM payments WHERE id = :id", id=payment_id)
    with pytest.raises(Exception, match="receipt_number"):
        run_sql("UPDATE payments SET receipt_number = 99 WHERE id = :id", id=payment_id)


# ---------------------------------------------------------------- concurrencia


def _race(settings: Settings, actor_id: UUID, work: Any) -> list[Any]:
    assert TEST_DATABASE_URL is not None

    async def run() -> list[Any]:
        engine = create_engine(TEST_DATABASE_URL)
        factory = create_session_factory(engine)

        async def attempt(index: int) -> Any:
            async with factory() as session:
                return await work(Finance(session, settings), index)

        try:
            return list(
                await asyncio.gather(*(attempt(i) for i in range(20)), return_exceptions=True)
            )
        finally:
            await engine.dispose()

    return asyncio.run(run())


@requires_database
def test_veinte_cobros_simultaneos_no_repiten_numero(caja: Caja, settings: Settings) -> None:
    """Criterio de S6: no hay dos comprobantes con el mismo número bajo carga concurrente."""

    async def work(finance: Finance, index: int) -> Any:
        data = PaymentInput(
            patient_id=UUID(caja.patient_id),
            amount=Decimal("10.00"),
            method=PaymentMethod.EFECTIVO,
            concept=f"Abono {index}",
            idempotency_key=f"carga-{index:04d}",
        )
        return await finance.register().execute(caja.admin_id, data, RequestContext())

    results = _race(settings, caja.admin_id, work)
    assert not [r for r in results if isinstance(r, BaseException)], results
    numbers = [r.payment.receipt_number for r in results]
    assert len(set(numbers)) == 20
    assert run_sql("SELECT count(DISTINCT receipt_number), count(*) FROM payments") == [(20, 20)]


@requires_database
def test_misma_clave_a_la_vez_cobra_una_sola_vez(caja: Caja, settings: Settings) -> None:
    async def work(finance: Finance, index: int) -> Any:
        data = PaymentInput(
            patient_id=UUID(caja.patient_id),
            amount=Decimal("80.00"),
            method=PaymentMethod.TARJETA_CREDITO,
            concept="Endodoncia",
            idempotency_key="doble-clic-0001",
        )
        return await finance.register().execute(caja.admin_id, data, RequestContext())

    results = _race(settings, caja.admin_id, work)
    assert not [r for r in results if isinstance(r, BaseException)], results
    assert len({r.payment.id for r in results}) == 1
    assert sum(1 for r in results if not r.replayed) == 1
    assert run_sql("SELECT count(*) FROM payments") == [(1,)]
    assert run_sql("SELECT count(*) FROM audit_log WHERE action = 'payment_registered'") == [(1,)]


@requires_database
def test_dos_cierres_a_la_vez_no_cuentan_el_mismo_cobro(caja: Caja, settings: Settings) -> None:
    for _ in range(3):
        caja.pay("20.00")

    async def work(finance: Finance, index: int) -> Any:
        return await finance.close().execute(caja.admin_id, None, None, RequestContext())

    results = _race(settings, caja.admin_id, work)
    closures = [r for r in results if isinstance(r, CashClosure)]
    rejected = [r for r in results if isinstance(r, DomainError)]
    assert len(closures) == 1 and closures[0].payments_count == 3
    assert len(rejected) == 19 and {r.code for r in rejected} == {"nothing_to_close"}
    assert run_sql("SELECT count(*) FROM cash_closures") == [(1,)]
    assert run_sql("SELECT count(DISTINCT cash_closure_id) FROM payments") == [(1,)]


@requires_database
def test_veinte_anulaciones_a_la_vez_anulan_una_sola_vez(caja: Caja, settings: Settings) -> None:
    payment_id = UUID(caja.pay("30.00").json()["id"])

    async def work(finance: Finance, index: int) -> Any:
        return await finance.void().execute(
            caja.admin_id, payment_id, f"Error de digitación {index}", RequestContext()
        )

    results = _race(settings, caja.admin_id, work)
    voided = [r for r in results if not isinstance(r, BaseException)]
    rejected = [r for r in results if isinstance(r, DomainError)]
    assert len(voided) == 1
    assert len(rejected) == 19 and {r.code for r in rejected} == {"payment_already_voided"}
    assert run_sql("SELECT count(*) FROM audit_log WHERE action = 'payment_voided'") == [(1,)]
    assert run_sql("SELECT void_reason FROM payments") == [(voided[0].void_reason,)]


@requires_database
def test_anular_y_cerrar_a_la_vez_deja_el_cierre_cuadrado(caja: Caja, settings: Settings) -> None:
    """Si el cierre gana, la anulación se rechaza; si gana la anulación, el cierre cuenta
    el cobro como anulado. Nunca queda un cobro anulado contado como válido."""
    payment_ids = [UUID(caja.pay("25.00").json()["id"]) for _ in range(10)]

    async def work(finance: Finance, index: int) -> Any:
        if index < 10:
            return await finance.void().execute(
                caja.admin_id, payment_ids[index], "Cobro duplicado", RequestContext()
            )
        return await finance.close().execute(caja.admin_id, None, None, RequestContext())

    results = _race(settings, caja.admin_id, work)
    unexpected = [
        r
        for r in results
        if isinstance(r, BaseException)
        and not (isinstance(r, DomainError) and r.code in {"payment_closed", "nothing_to_close"})
    ]
    assert not unexpected, unexpected
    closures = [r for r in results if isinstance(r, CashClosure)]
    # Si algo falla, el mensaje muestra qué devolvió cada uno de los veinte intentos.
    assert sum(c.payments_count + c.voided_count for c in closures) == 10, results
    # El recuento de anulados de cada cierre coincide con lo que quedó en la base.
    for closure in closures:
        assert run_sql(
            "SELECT count(*) FROM payments WHERE cash_closure_id = :id AND voided_at IS NOT NULL",
            id=str(closure.id),
        ) == [(closure.voided_count,)], results
    open_rows = run_sql("SELECT received_at FROM payments WHERE cash_closure_id IS NULL")
    assert open_rows == [], (open_rows, results)


@requires_database
def test_cobro_con_la_cita_de_otro_paciente_y_cierres_al_reves(caja: Caja) -> None:
    other = caja.new_patient("8-777-999")
    dentist_id = str(run_sql("SELECT id FROM users WHERE email = 'doctora@example.com'")[0][0])
    start = (datetime.now(UTC) + timedelta(days=3)).replace(minute=0, second=0, microsecond=0)
    booked = caja.post(
        "/agenda/appointments",
        {
            "patient_id": other,
            "dentist_id": dentist_id,
            "starts_at": start.isoformat(),
            "ends_at": (start + timedelta(minutes=30)).isoformat(),
            "reasons": ["Control"],
        },
    )
    assert booked.status_code == 201, booked.text
    wrong = caja.pay(appointment_id=booked.json()["id"])
    assert wrong.status_code == 422 and error_code(wrong) == "appointment_patient_mismatch"
    assert run_sql("SELECT count(*) FROM payments") == [(0,)]
    ok = caja.pay(patient_id=other, appointment_id=booked.json()["id"])
    assert ok.status_code == 201 and ok.json()["appointment_id"] == booked.json()["id"]

    now = datetime.now(UTC)
    backwards = caja.client.get(
        f"{API}/cash-closures",
        params={"from": now.isoformat(), "to": (now - timedelta(days=1)).isoformat()},
        headers=caja.reception,
    )
    assert backwards.status_code == 422 and error_code(backwards) == "invalid_period"


@requires_database
def test_dos_cierres_a_la_vez_van_de_a_uno(caja: Caja, settings: Settings) -> None:
    """Mientras un cierre no termina, otro no puede tomar cobros: espera el candado y luego
    responde nothing_to_close. Sin el candado, dos cierres podían bloquearse entre sí."""
    from sqlalchemy import func, select

    from app.modules.finance.infrastructure.repositories import (
        CASH_CLOSURE_LOCK_KEY,
        SqlClosureRepository,
        SqlPaymentRepository,
    )

    assert TEST_DATABASE_URL is not None
    database_url = TEST_DATABASE_URL
    caja.pay("25.00")

    async def run() -> tuple[bool, bool, Any]:
        engine = create_engine(database_url)
        factory = create_session_factory(engine)
        try:
            async with factory() as first, factory() as probe:
                now = datetime.now(UTC)
                closure = CashClosure(id=uuid4(), closed_by=caja.admin_id, closed_at=now)
                await SqlClosureRepository(first).add(closure)
                claimed = await SqlPaymentRepository(first).claim_open(closure.id, now)
                assert len(claimed) == 1
                try_lock = select(func.pg_try_advisory_xact_lock(CASH_CLOSURE_LOCK_KEY))
                held = not await probe.scalar(try_lock)
                await probe.rollback()

                async def close_again() -> CashClosure:
                    async with factory() as session:
                        return (
                            await Finance(session, settings)
                            .close()
                            .execute(caja.admin_id, None, None, RequestContext())
                        )

                second = asyncio.create_task(close_again())
                await asyncio.sleep(0.5)
                waited = not second.done()
                await first.rollback()
                result = await asyncio.gather(second, return_exceptions=True)
                return held, waited, result[0]
        finally:
            await engine.dispose()

    held, waited, result = asyncio.run(run())
    assert held, "el cierre en curso no tiene el candado"
    assert waited, "el segundo cierre no esperó al primero"
    # El primero se deshizo: el segundo toma el cobro que quedó abierto.
    assert isinstance(result, CashClosure) and result.payments_count == 1, result
