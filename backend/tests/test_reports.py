"""S8: reportes del consultorio y consulta de la bitácora.

Criterio del sprint: "Los reportes coinciden con los datos de prueba". Se cargan citas,
cobros y pacientes conocidos y se comparan los números uno por uno.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.modules.identity.domain.entities import Role
from app.modules.reports.domain.entities import AppointmentsReport, ReportPeriod, rate
from tests.conftest import UserFactory, bearer, login, requires_database, run_sql

API = "/api/v1"
PANAMA = timezone(timedelta(hours=-5))


def error_code(response: Any) -> str:
    code: str = response.json()["error"]["code"]
    return code


# ---------------------------------------------------------------- unidades


def test_periodo_en_hora_de_panama() -> None:
    period = ReportPeriod(date(2026, 12, 1), date(2026, 12, 31), "America/Panama")
    assert period.since == datetime(2026, 12, 1, 5, tzinfo=UTC)
    assert period.until == datetime(2027, 1, 1, 5, tzinfo=UTC)
    assert len(period.days) == 31
    with pytest.raises(Exception, match="anterior"):
        ReportPeriod(date(2026, 12, 2), date(2026, 12, 1), "America/Panama")
    with pytest.raises(Exception, match="366"):
        ReportPeriod(date(2025, 1, 1), date(2026, 1, 2), "America/Panama")


def test_tasas() -> None:
    assert rate(1, 3) == Decimal("33.3")
    assert rate(0, 0) is None
    period = ReportPeriod(date(2026, 12, 1), date(2026, 12, 1), "America/Panama")
    empty = AppointmentsReport(period, {}, [], [], [])
    assert empty.total == 0 and empty.no_show_rate is None and empty.cancellation_rate is None


# ---------------------------------------------------------------- datos de prueba


@dataclass
class Clinica:
    client: TestClient
    admin: dict[str, str]
    reception: dict[str, str]
    dentist: dict[str, str]
    marta: str
    luis: str

    def patient(self, cedula: str) -> str:
        response = self.client.post(
            f"{API}/patients",
            json={
                "cedula": cedula,
                "first_name": "Ana",
                "last_name": "Ríos",
                "birth_date": "1991-03-04",
            },
            headers=self.reception,
        )
        assert response.status_code == 201, response.text
        patient_id: str = response.json()["patient"]["id"]
        return patient_id

    def appointment(
        self,
        patient_id: str,
        dentist_id: str,
        day: date,
        hour: int,
        status: str,
        reasons: tuple[str, ...] = ("Control",),
    ) -> str:
        start = datetime.combine(day, time(hour), tzinfo=PANAMA)
        response = self.client.post(
            f"{API}/agenda/appointments",
            json={
                "patient_id": patient_id,
                "dentist_id": dentist_id,
                "starts_at": start.isoformat(),
                "ends_at": (start + timedelta(minutes=30)).isoformat(),
                "reasons": list(reasons),
            },
            headers=self.reception,
        )
        assert response.status_code == 201, response.text
        appointment_id: str = response.json()["id"]
        run_sql(
            "UPDATE appointments SET status = CAST(:status AS varchar), "
            "cancel_reason = CASE WHEN CAST(:status AS varchar) = 'cancelada' THEN 'x' END "
            "WHERE id = :id",
            status=status,
            id=appointment_id,
        )
        return appointment_id

    def pay(self, patient_id: str, amount: str, method: str) -> str:
        response = self.client.post(
            f"{API}/payments",
            json={
                "patient_id": patient_id,
                "amount": amount,
                "method": method,
                "concept": "Consulta",
            },
            headers={**self.reception, "Idempotency-Key": uuid4().hex},
        )
        assert response.status_code == 201, response.text
        payment_id: str = response.json()["id"]
        return payment_id


@pytest.fixture
def clinica(client: TestClient, make_user: UserFactory) -> Clinica:
    make_user()
    make_user("recepcion@example.com", roles=(Role.RECEPCION,))
    marta = make_user("marta@example.com", roles=(Role.ODONTOLOGO,), full_name="Marta Cruz")
    luis = make_user("luis@example.com", roles=(Role.ODONTOLOGO,), full_name="Luis Vega")
    return Clinica(
        client=client,
        admin=bearer(login(client)),
        reception=bearer(login(client, "recepcion@example.com")),
        dentist=bearer(login(client, "marta@example.com")),
        marta=str(marta.id),
        luis=str(luis.id),
    )


def today_panama() -> date:
    return datetime.now(PANAMA).date()


@requires_database
def test_reporte_de_citas_coincide_con_los_datos(clinica: Clinica) -> None:
    day = today_panama() + timedelta(days=5)
    ana, beto, caro = (clinica.patient(c) for c in ("8-1-1", "8-2-2", "8-3-3"))
    marta, luis = clinica.marta, clinica.luis
    clinica.appointment(ana, marta, day, 9, "atendida", ("Limpieza",))
    clinica.appointment(ana, marta, day, 10, "atendida", ("Limpieza", "Control"))
    clinica.appointment(beto, marta, day, 11, "no_asistio")
    clinica.appointment(caro, marta, day, 12, "cancelada")
    clinica.appointment(caro, marta, day, 14, "confirmada")
    # 21:00 en Panamá es el día siguiente en UTC: debe contar en ``day``.
    clinica.appointment(beto, marta, day, 21, "pendiente", ("Urgencia",))
    clinica.appointment(beto, luis, day, 9, "atendida")
    clinica.appointment(caro, luis, day, 10, "no_asistio")
    clinica.appointment(ana, luis, day, 11, "reprogramada")
    clinica.appointment(ana, luis, day + timedelta(days=1), 9, "pendiente")

    response = clinica.client.get(
        f"{API}/reports/appointments?from={day}&to={day}", headers=clinica.admin
    )
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["period"] == {
        "start": str(day),
        "end": str(day),
        "timezone": "America/Panama",
    }
    assert report["by_status"] == {
        "pendiente": 1,
        "confirmada": 1,
        "atendida": 3,
        "no_asistio": 2,
        "cancelada": 1,
        "reprogramada": 1,
    }
    assert report["total"] == 8
    assert report["no_show_rate"] == "40.0"
    assert report["cancellation_rate"] == "12.5"
    assert report["by_dentist"] == [
        {
            "dentist_id": marta,
            "dentist_name": "Marta Cruz",
            "total": 6,
            "attended": 2,
            "no_show": 1,
        },
        {"dentist_id": luis, "dentist_name": "Luis Vega", "total": 2, "attended": 1, "no_show": 1},
    ]
    assert report["by_day"] == [{"date": str(day), "total": 8, "attended": 3, "no_show": 2}]
    assert report["top_reasons"][:3] == [
        {"reason": "Control", "count": 6},
        {"reason": "Limpieza", "count": 2},
        {"reason": "Urgencia", "count": 1},
    ]

    two_days = clinica.client.get(
        f"{API}/reports/appointments?from={day}&to={day + timedelta(days=1)}&dentist_id={luis}",
        headers=clinica.dentist,
    ).json()
    assert two_days["total"] == 3
    assert [d["total"] for d in two_days["by_day"]] == [2, 1]
    assert two_days["by_dentist"][0]["dentist_name"] == "Luis Vega"

    patients = clinica.client.get(
        f"{API}/reports/patients?from={day}&to={day}", headers=clinica.dentist
    ).json()
    assert patients["attended_patients"] == 2  # Ana (dos citas) y Beto
    assert patients["new_patients"] == 0  # se registraron hoy, no ese día


@requires_database
def test_reporte_de_ingresos_y_pacientes_de_hoy(clinica: Clinica) -> None:
    ana, beto, caro = (clinica.patient(c) for c in ("8-1-1", "8-2-2", "8-3-3"))
    clinica.pay(ana, "40.00", "efectivo")
    clinica.pay(ana, "60.00", "yappy")
    clinica.pay(beto, "25.50", "tarjeta_credito")
    voided = clinica.pay(caro, "10.00", "efectivo")
    response = clinica.client.post(
        f"{API}/payments/{voided}/void", json={"reason": "Duplicado"}, headers=clinica.admin
    )
    assert response.status_code == 200, response.text
    assert clinica.client.delete(f"{API}/patients/{caro}", headers=clinica.admin).status_code == 204

    today = today_panama()
    income = clinica.client.get(f"{API}/reports/income", headers=clinica.admin).json()
    assert income["period"]["start"] == str(today.replace(day=1))
    assert income["period"]["end"] == str(today)
    assert income["total"] == "125.50"
    assert income["count"] == 3
    assert income["average"] == "41.83"
    assert income["patients_paying"] == 2
    assert income["by_method"] == {
        "efectivo": "40.00",
        "tarjeta_credito": "25.50",
        "yappy": "60.00",
    }
    assert income["voided_total"] == "10.00" and income["voided_count"] == 1
    assert {"date": str(today), "total": "125.50", "count": 3} in income["by_day"]
    assert sum(Decimal(d["total"]) for d in income["by_day"]) == Decimal("125.50")

    patients = clinica.client.get(
        f"{API}/reports/patients?from={today}&to={today}", headers=clinica.admin
    ).json()
    assert patients["new_patients"] == 2  # el borrado no cuenta
    assert patients["active_patients"] == 2
    assert patients["by_day"] == [{"date": str(today), "new_patients": 2}]

    empty = clinica.client.get(
        f"{API}/reports/income?from=2020-01-01&to=2020-01-02", headers=clinica.admin
    ).json()
    assert empty["total"] == "0.00" and empty["average"] is None
    assert [d["total"] for d in empty["by_day"]] == ["0.00", "0.00"]


@requires_database
def test_permisos_y_periodos_de_los_reportes(clinica: Clinica, make_user: UserFactory) -> None:
    client = clinica.client
    assert client.get(f"{API}/reports/income", headers=clinica.dentist).status_code == 403
    assert client.get(f"{API}/reports/appointments", headers=clinica.reception).status_code == 403
    assert client.get(f"{API}/reports/patients", headers=clinica.reception).status_code == 403
    assert client.get(f"{API}/reports/appointments").status_code == 401
    backwards = client.get(
        f"{API}/reports/appointments?from=2026-12-10&to=2026-12-01", headers=clinica.admin
    )
    assert backwards.status_code == 422 and error_code(backwards) == "invalid_period"
    too_long = client.get(
        f"{API}/reports/income?from=2024-01-01&to=2026-01-01", headers=clinica.admin
    )
    assert too_long.status_code == 422
    only_to = client.get(f"{API}/reports/income?to=2026-03-15", headers=clinica.admin).json()
    assert only_to["period"]["start"] == "2026-03-01"


# ---------------------------------------------------------------- bitácora


@requires_database
def test_consulta_de_la_bitacora(clinica: Clinica) -> None:
    client = clinica.client
    patients = [clinica.patient(f"8-9-{n}") for n in range(5)]
    response = client.get(f"{API}/audit-log?action=patient_created&limit=2", headers=clinica.admin)
    assert response.status_code == 200, response.text
    first = response.json()
    assert len(first["items"]) == 2 and first["next_cursor"]
    entry = first["items"][0]
    assert entry["action"] == "patient_created"
    assert entry["entity_type"] == "patient" and entry["entity_id"] == patients[-1]
    assert entry["actor_name"] == "Persona de Prueba"

    seen = [i["id"] for i in first["items"]]
    cursor = first["next_cursor"]
    while cursor:
        page = client.get(
            f"{API}/audit-log?action=patient_created&limit=2&cursor={cursor}",
            headers=clinica.admin,
        ).json()
        seen += [i["id"] for i in page["items"]]
        cursor = page["next_cursor"]
    assert len(seen) == len(set(seen)) == 5

    one = client.get(
        f"{API}/audit-log?entity_type=patient&entity_id={patients[0]}", headers=clinica.admin
    ).json()
    assert [i["action"] for i in one["items"]] == ["patient_created"]

    future = (datetime.now(UTC) + timedelta(days=1)).isoformat().replace("+00:00", "Z")
    assert client.get(f"{API}/audit-log?from={future}", headers=clinica.admin).json()["items"] == []
    viewed = run_sql(
        "SELECT details FROM audit_log WHERE action = 'audit_log_viewed' ORDER BY occurred_at"
    )
    assert viewed[0] == ({"filters": ["action"], "page": False},)
    assert viewed[1] == ({"filters": ["action"], "page": True},)


@requires_database
def test_bitacora_rechaza_lo_invalido(clinica: Clinica) -> None:
    client = clinica.client
    assert client.get(f"{API}/audit-log", headers=clinica.reception).status_code == 403
    bad = client.get(f"{API}/audit-log?cursor=no-es-un-cursor", headers=clinica.admin)
    assert bad.status_code == 422 and error_code(bad) == "invalid_cursor"
    naive = "MjAyNi0xMi0xMlQwMDowMDowMHw0MmM3"  # fecha sin zona
    assert client.get(f"{API}/audit-log?cursor={naive}", headers=clinica.admin).status_code == 422
    period = client.get(
        f"{API}/audit-log?from=2026-12-12T10:00:00Z&to=2026-12-12T09:00:00Z",
        headers=clinica.admin,
    )
    assert period.status_code == 422 and error_code(period) == "invalid_period"
    action = client.get(f"{API}/audit-log?action=DROP TABLE", headers=clinica.admin)
    assert action.status_code == 422
