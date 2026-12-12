import asyncio
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.exc import DBAPIError

from app.modules.clinical import composition as clinical_composition
from app.modules.clinical.api.charts import (
    OdontogramData,
    PeriodontogramData,
    perio_summary,
)
from app.modules.clinical.composition import make_void_document
from app.modules.clinical.domain.entities import PlanItem, PlanItemStatus, TreatmentPlan
from app.modules.identity.domain.entities import Role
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
from tests.test_clinic_time import NightClock

API = "/api/v1/clinical"
PANAMA = timezone(timedelta(hours=-5))


def error_code(response: Any) -> str:
    code: str = response.json()["error"]["code"]
    return code


def audit(action: str) -> list[tuple[Any, ...]]:
    return run_sql(
        "SELECT entity_id, details FROM audit_log WHERE action = :action ORDER BY occurred_at",
        action=action,
    )


ODONTOGRAM: dict[str, Any] = {
    "dentition": "mixta",
    "teeth": [
        {"tooth": 16, "findings": ["endodoncia", "corona"], "surfaces": {}},
        {
            "tooth": 26,
            "findings": [],
            "surfaces": {"O": "caries", "M": "obturacion_resina", "D": "sellante"},
            "note": "Revisar en 6 meses",
        },
        {"tooth": 38, "findings": ["retenido", "extraccion_indicada"], "surfaces": {}},
        {"tooth": 55, "findings": ["en_erupcion"], "surfaces": {"V": "desgaste"}},
        {"tooth": 46, "findings": ["ausente"], "surfaces": {}},
    ],
}


def perio_tooth(tooth: int, depths: list[int | None], bleeding: int = 0) -> dict[str, Any]:
    return {
        "tooth": tooth,
        "probing_depth": depths,
        "gingival_margin": [0, 0, 0, -1, 0, 0],
        "bleeding": [i < bleeding for i in range(6)],
        "plaque": [True, False, False, False, False, False],
        "mobility": 1,
        "furcation": None,
    }


# ---------------------------------------------------------------- unidades


def test_plan_calcula_total_y_avance() -> None:
    plan = TreatmentPlan(patient_id=uuid4(), title="P", created_by=None)
    assert plan.progress_percent == 0
    plan.items = [
        PlanItem(
            plan_id=plan.id, position=1, phase="1", description="a", estimated_cost=Decimal(10)
        ),
        PlanItem(
            plan_id=plan.id,
            position=2,
            phase="2",
            description="b",
            estimated_cost=Decimal(25),
            status=PlanItemStatus.COMPLETADO,
        ),
        PlanItem(plan_id=plan.id, position=3, phase="3", description="c"),
    ]
    assert plan.total_estimated == 35
    assert plan.progress_percent == 33


def test_odontograma_valida_dientes_y_simbolos() -> None:
    data = OdontogramData.model_validate(ODONTOGRAM)
    assert data.model_dump(mode="json") == {
        **ODONTOGRAM,
        "teeth": [{"note": None, **t} for t in ODONTOGRAM["teeth"]],
    }
    bad_cases: list[dict[str, Any]] = [
        {"dentition": "permanente", "teeth": [{"tooth": 55}]},
        {"dentition": "temporal", "teeth": [{"tooth": 16}]},
        {"teeth": [{"tooth": 19}]},
        {"teeth": [{"tooth": 16}, {"tooth": 16}]},
        {"teeth": [{"tooth": 16, "findings": ["caries"]}]},
        {"teeth": [{"tooth": 16, "surfaces": {"X": "caries"}}]},
        {"teeth": [{"tooth": 16, "surfaces": {"O": "corona"}}]},
        {"teeth": [{"tooth": 16, "findings": ["corona", "corona"]}]},
        {"teeth": [{"tooth": 16, "color": "rojo"}]},
    ]
    for case in bad_cases:
        with pytest.raises(ValidationError):
            OdontogramData.model_validate(case)


def test_periodontograma_valida_y_resume() -> None:
    data = PeriodontogramData.model_validate(
        {
            "teeth": [
                perio_tooth(16, [3, 4, 6, 2, 2, None], bleeding=3),
                perio_tooth(26, [2, 2, 2, 2, 2, 2]),
                {"tooth": 36, "missing": True},
            ]
        }
    )
    summary = perio_summary(data)
    assert summary.sites_measured == 11
    assert summary.sites_4mm_or_more == 2
    assert summary.sites_6mm_or_more == 1
    assert summary.bleeding_percent == 25.0
    assert summary.plaque_percent == pytest.approx(16.7)
    assert perio_summary(PeriodontogramData()).bleeding_percent == 0.0
    for case in (
        {"teeth": [perio_tooth(55, [1] * 6)]},
        {"teeth": [perio_tooth(16, [1] * 5)]},
        {"teeth": [perio_tooth(16, [21] * 6)]},
        {"teeth": [{"tooth": 16, "mobility": 4}]},
        {"teeth": [perio_tooth(16, [1] * 6), perio_tooth(16, [1] * 6)]},
    ):
        with pytest.raises(ValidationError):
            PeriodontogramData.model_validate(case)


# ---------------------------------------------------------------- API


@dataclass
class Clinic:
    client: TestClient
    admin: dict[str, str]
    dentist: dict[str, str]
    reception: dict[str, str]
    dentist_id: str
    patient_id: str

    def post(self, path: str, body: dict[str, Any], who: dict[str, str] | None = None) -> Any:
        return self.client.post(f"{API}{path}", json=body, headers=who or self.dentist)

    def get(self, path: str, who: dict[str, str] | None = None) -> Any:
        return self.client.get(f"{API}{path}", headers=who or self.dentist)

    def evolution(self, **overrides: Any) -> dict[str, Any]:
        body: dict[str, Any] = {
            "findings": "Caries oclusal en 26.",
            "procedure": "Resina compuesta en 26 O.",
            "instructions": "No comer en dos horas.",
            "signature_name": "Dra. Marta Cruz",
            "confirmed": True,
        }
        body.update(overrides)
        return body

    def started_appointment(self) -> str:
        """Cita confirmada que ya empezó (se mueve en la base para simular el tiempo)."""
        day = datetime.now(PANAMA).date() + timedelta(days=3)
        start = datetime.combine(day, time(9), tzinfo=PANAMA)
        response = self.client.post(
            "/api/v1/agenda/appointments",
            json={
                "patient_id": self.patient_id,
                "dentist_id": self.dentist_id,
                "starts_at": start.isoformat(),
                "ends_at": (start + timedelta(minutes=30)).isoformat(),
                "reasons": ["Control"],
            },
            headers=self.reception,
        )
        assert response.status_code == 201, response.text
        appointment_id: str = response.json()["id"]
        run_sql(
            "UPDATE appointments SET starts_at = now() - interval '1 hour', "
            "ends_at = now() - interval '30 minutes' WHERE id = :id",
            id=appointment_id,
        )
        return appointment_id


@pytest.fixture
def clinic(client: TestClient, make_user: UserFactory) -> Clinic:
    make_user()
    admin = bearer(login(client))
    make_user("recepcion@example.com", roles=(Role.RECEPCION,))
    reception = bearer(login(client, "recepcion@example.com"))
    dentist = make_user("doctora@example.com", roles=(Role.ODONTOLOGO,), full_name="Marta Cruz")
    response = client.post(
        "/api/v1/patients",
        json={
            "cedula": "8-123-456",
            "first_name": "José",
            "last_name": "Pérez",
            "birth_date": "1990-05-12",
        },
        headers=reception,
    )
    assert response.status_code == 201, response.text
    return Clinic(
        client=client,
        admin=admin,
        dentist=bearer(login(client, "doctora@example.com")),
        reception=reception,
        dentist_id=str(dentist.id),
        patient_id=response.json()["patient"]["id"],
    )


@requires_database
def test_catalogo_de_procedimientos(clinic: Clinic) -> None:
    body = {"code": "D2391", "name": "Resina una superficie", "default_price": "45.00"}
    denied = clinic.post("/procedures", body, clinic.dentist)
    assert denied.status_code == 403
    created = clinic.post("/procedures", body, clinic.admin)
    assert created.status_code == 201, created.text
    procedure = created.json()
    assert procedure["default_price"] == "45.00" and procedure["active"] is True
    for code in ("D2391", "d2391"):
        duplicate = clinic.post("/procedures", {**body, "code": code}, clinic.admin)
        assert duplicate.status_code == 409 and error_code(duplicate) == "procedure_code_exists"
    url = f"{API}/procedures/{procedure['id']}"
    patched = clinic.client.patch(url, json={"active": False}, headers=clinic.admin)
    assert patched.json()["active"] is False
    same = clinic.client.patch(url, json={"active": False}, headers=clinic.admin)
    assert same.status_code == 200
    blank = clinic.client.patch(url, json={"name": None}, headers=clinic.admin)
    assert blank.status_code == 422 and error_code(blank) == "required_field"
    assert clinic.get("/procedures", clinic.reception).json() == []
    listed = clinic.get("/procedures?include_inactive=true", clinic.reception).json()
    assert [p["code"] for p in listed] == ["D2391"]
    missing = clinic.client.patch(
        f"{API}/procedures/{clinic.patient_id}", json={"active": True}, headers=clinic.admin
    )
    assert missing.status_code == 404 and error_code(missing) == "procedure_not_found"
    assert len(audit("procedure_updated")) == 1


@requires_database
def test_de_noche_la_fase_terminada_lleva_la_fecha_de_la_clinica(
    clinic: Clinic, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(clinical_composition, "_CLOCK", NightClock())
    body = {
        "title": "Control",
        "items": [{"phase": "Fase 1", "description": "Profilaxis", "status": "completado"}],
    }
    created = clinic.post(f"/patients/{clinic.patient_id}/plans", body)
    assert created.status_code == 201, created.text
    assert created.json()["items"][0]["end_date"] == "2026-12-11"


@requires_database
def test_plan_de_tratamiento(clinic: Clinic) -> None:
    procedure = clinic.post(
        "/procedures", {"code": "D1110", "name": "Profilaxis"}, clinic.admin
    ).json()
    body = {
        "title": "Rehabilitación",
        "items": [
            {
                "phase": "Fase 1: higiene",
                "description": "Profilaxis y detartraje",
                "procedure_id": procedure["id"],
                "estimated_cost": "40.00",
            },
            {
                "phase": "Fase 2: operatoria",
                "description": "Resinas",
                "teeth": [26, 36],
                "estimated_cost": "90.00",
                "status": "completado",
            },
        ],
    }
    assert (
        clinic.post(f"/patients/{clinic.patient_id}/plans", body, clinic.reception).status_code
        == 403
    )
    created = clinic.post(f"/patients/{clinic.patient_id}/plans", body)
    assert created.status_code == 201, created.text
    plan = created.json()
    assert plan["total_estimated"] == "130.00" and plan["progress_percent"] == 50
    assert [i["position"] for i in plan["items"]] == [1, 2]
    assert plan["items"][1]["end_date"] is not None
    plan_id = plan["id"]
    # Recepción ve los planes para cotizar.
    assert clinic.get(f"/patients/{clinic.patient_id}/plans", clinic.reception).status_code == 200
    renamed = clinic.client.patch(
        f"{API}/plans/{plan_id}", json={"title": "Plan 2027"}, headers=clinic.dentist
    )
    assert renamed.json()["title"] == "Plan 2027"
    added = clinic.post(f"/plans/{plan_id}/items", {"phase": "Fase 3", "description": "Corona"})
    assert added.status_code == 201 and len(added.json()["items"]) == 3
    third = added.json()["items"][2]
    assert third["position"] == 3
    bad_teeth = clinic.post(
        f"/plans/{plan_id}/items", {"phase": "X", "description": "Y", "teeth": [19]}
    )
    assert bad_teeth.status_code == 422 and error_code(bad_teeth) == "invalid_teeth"
    item_url = f"{API}/plans/{plan_id}/items/{plan['items'][0]['id']}"
    bad_dates = clinic.client.patch(
        item_url,
        json={"start_date": "2027-01-10", "end_date": "2027-01-01"},
        headers=clinic.dentist,
    )
    assert bad_dates.status_code == 422 and error_code(bad_dates) == "invalid_period"
    approved = clinic.client.patch(item_url, json={"status": "aprobado"}, headers=clinic.dentist)
    assert approved.json()["items"][0]["status"] == "aprobado"
    locked = clinic.client.delete(item_url, headers=clinic.dentist)
    assert locked.status_code == 409 and error_code(locked) == "plan_item_locked"
    removed = clinic.client.delete(
        f"{API}/plans/{plan_id}/items/{third['id']}", headers=clinic.dentist
    )
    assert removed.status_code == 200 and len(removed.json()["items"]) == 2
    gone = clinic.client.delete(
        f"{API}/plans/{plan_id}/items/{third['id']}", headers=clinic.dentist
    )
    assert gone.status_code == 404 and error_code(gone) == "plan_item_not_found"
    assert clinic.get(f"/plans/{clinic.patient_id}").status_code == 404
    missing_patient = clinic.post(f"/patients/{plan_id}/plans", body)
    assert missing_patient.status_code == 404 and error_code(missing_patient) == "patient_not_found"
    # La auditoría guarda ids y nombres de campos, nunca el contenido clínico.
    details = [str(row[1]) for row in audit("treatment_plan_item_updated")]
    assert details and all("Profilaxis" not in d for d in details)


@requires_database
def test_evolucion_firmada_atiende_la_cita_y_no_se_edita(clinic: Clinic) -> None:
    appointment_id = clinic.started_appointment()
    plan = clinic.post(
        f"/patients/{clinic.patient_id}/plans",
        {"title": "Plan", "items": [{"phase": "Operatoria", "description": "Resina 26"}]},
    ).json()
    item_id = plan["items"][0]["id"]
    url = f"/patients/{clinic.patient_id}/evolutions"
    unconfirmed = clinic.post(url, clinic.evolution(confirmed=False))
    assert unconfirmed.status_code == 422
    assert clinic.post(url, clinic.evolution(), clinic.reception).status_code == 403
    signed = clinic.post(
        url,
        clinic.evolution(
            appointment_id=appointment_id, plan_item_id=item_id, plan_item_status="completado"
        ),
    )
    assert signed.status_code == 201, signed.text
    evolution = signed.json()
    assert evolution["appointment_id"] == appointment_id and evolution["addenda"] == []
    # La cita quedó atendida en la misma operación y la fase del plan, completada.
    assert run_sql("SELECT status FROM appointments WHERE id = :id", id=appointment_id) == [
        ("atendida",)
    ]
    item = clinic.get(f"/plans/{plan['id']}").json()["items"][0]
    assert item["status"] == "completado" and item["start_date"] and item["end_date"]
    # Una segunda evolución para la misma cita se rechaza: se usa una adenda.
    again = clinic.post(url, clinic.evolution(appointment_id=appointment_id))
    assert again.status_code == 409 and error_code(again) == "evolution_already_recorded"
    addendum = clinic.post(f"/evolutions/{evolution['id']}/addenda", {"text": "Se indicó flúor."})
    assert addendum.status_code == 201 and len(addendum.json()["addenda"]) == 1
    listed = clinic.get(url).json()
    assert [e["id"] for e in listed] == [evolution["id"]]
    assert clinic.get(f"/evolutions/{evolution['id']}").json()["addenda"][0]["text"]
    assert clinic.get(f"/evolutions/{clinic.patient_id}").status_code == 404
    assert clinic.post(f"/evolutions/{clinic.patient_id}/addenda", {"text": "x"}).status_code == 404
    # La fase citada en una evolución firmada no se puede borrar (ni aunque vuelva a
    # «propuesto»).
    clinic.client.patch(
        f"{API}/plans/{plan['id']}/items/{item_id}",
        json={"status": "propuesto"},
        headers=clinic.dentist,
    )
    locked = clinic.client.delete(
        f"{API}/plans/{plan['id']}/items/{item_id}", headers=clinic.dentist
    )
    assert locked.status_code == 409 and error_code(locked) == "plan_item_locked"
    # La base impide cambiar o borrar la nota firmada y sus adendas.
    for sql in (
        "UPDATE evolutions SET findings = 'otro' WHERE id = :id",
        "DELETE FROM evolutions WHERE id = :id",
        "UPDATE evolution_addenda SET text = 'otro' WHERE evolution_id = :id",
        "DELETE FROM evolution_addenda WHERE evolution_id = :id",
    ):
        with pytest.raises(DBAPIError, match="solo insercion"):
            run_sql(sql, id=evolution["id"])
    details = [str(row[1]) for row in audit("evolution_signed")]
    assert details and all("Caries" not in d for d in details)


@requires_database
def test_evolucion_con_cita_que_no_corresponde(clinic: Clinic) -> None:
    appointment_id = clinic.started_appointment()
    other = clinic.client.post(
        "/api/v1/patients",
        json={
            "cedula": "8-999-111",
            "first_name": "Ana",
            "last_name": "Gómez",
            "birth_date": "1985-01-20",
        },
        headers=clinic.reception,
    ).json()["patient"]["id"]
    wrong = clinic.post(
        f"/patients/{other}/evolutions", clinic.evolution(appointment_id=appointment_id)
    )
    assert wrong.status_code == 422 and error_code(wrong) == "appointment_patient_mismatch"
    # Nada quedó a medias: la cita sigue confirmada y no hay evolución.
    assert run_sql("SELECT status FROM appointments WHERE id = :id", id=appointment_id) == [
        ("confirmada",)
    ]
    assert run_sql("SELECT count(*) FROM evolutions") == [(0,)]
    no_item = clinic.post(
        f"/patients/{clinic.patient_id}/evolutions",
        clinic.evolution(plan_item_status="completado"),
    )
    assert no_item.status_code == 422 and error_code(no_item) == "required_field"
    foreign_item = clinic.post(
        f"/patients/{other}/plans", {"title": "P", "items": [{"phase": "a", "description": "b"}]}
    ).json()["items"][0]["id"]
    mismatch = clinic.post(
        f"/patients/{clinic.patient_id}/evolutions", clinic.evolution(plan_item_id=foreign_item)
    )
    assert mismatch.status_code == 404 and error_code(mismatch) == "plan_item_not_found"
    plain = clinic.post(f"/patients/{clinic.patient_id}/evolutions", clinic.evolution())
    assert plain.status_code == 201 and plain.json()["appointment_id"] is None


@requires_database
def test_documento_con_cita_inexistente_o_de_otro_paciente(clinic: Clinic) -> None:
    appointment_id = clinic.started_appointment()
    other = clinic.client.post(
        "/api/v1/patients",
        json={
            "cedula": "8-999-222",
            "first_name": "Ana",
            "last_name": "Gómez",
            "birth_date": "1985-01-20",
        },
        headers=clinic.reception,
    ).json()["patient"]["id"]
    body = {"document_type": "receta", "title": "Receta", "content": "Reposo"}
    missing = clinic.post(
        f"/patients/{clinic.patient_id}/documents", {**body, "appointment_id": str(uuid4())}
    )
    assert missing.status_code == 404 and error_code(missing) == "appointment_not_found"
    wrong = clinic.post(f"/patients/{other}/documents", {**body, "appointment_id": appointment_id})
    assert wrong.status_code == 422 and error_code(wrong) == "appointment_patient_mismatch"
    assert run_sql("SELECT count(*) FROM clinical_documents") == [(0,)]
    ok = clinic.post(
        f"/patients/{clinic.patient_id}/documents", {**body, "appointment_id": appointment_id}
    )
    assert ok.status_code == 201 and ok.json()["appointment_id"] == appointment_id


@requires_database
def test_documentos_clinicos(clinic: Clinic) -> None:
    url = f"/patients/{clinic.patient_id}/documents"
    body = {"document_type": "receta", "title": "Receta", "content": "Ibuprofeno 400 mg c/8h"}
    issued = clinic.post(url, body)
    assert issued.status_code == 201, issued.text
    document = issued.json()
    assert document["voided_at"] is None
    assert clinic.post(url, {**body, "document_type": "factura"}).status_code == 422
    assert clinic.get(url, clinic.reception).status_code == 403
    assert [d["id"] for d in clinic.get(url).json()] == [document["id"]]
    assert clinic.get(f"/documents/{document['id']}").json()["content"].startswith("Ibuprofeno")
    voided = clinic.post(f"/documents/{document['id']}/void", {"reason": "Dosis equivocada"})
    assert voided.status_code == 200 and voided.json()["void_reason"] == "Dosis equivocada"
    again = clinic.post(f"/documents/{document['id']}/void", {"reason": "x"})
    assert again.status_code == 409 and error_code(again) == "document_already_voided"
    assert clinic.get(f"/documents/{clinic.patient_id}").status_code == 404
    assert clinic.post(f"/documents/{clinic.patient_id}/void", {"reason": "x"}).status_code == 404


@requires_database
def test_dos_anulaciones_a_la_vez_dejan_el_primer_motivo(clinic: Clinic) -> None:
    url = f"/patients/{clinic.patient_id}/documents"
    body = {"document_type": "receta", "title": "Receta", "content": "Amoxicilina 500 mg"}
    document_id = UUID(clinic.post(url, body).json()["id"])
    assert TEST_DATABASE_URL is not None

    async def run() -> list[Any]:
        engine = create_engine(TEST_DATABASE_URL)
        factory = create_session_factory(engine)

        async def attempt(index: int) -> Any:
            async with factory() as session:
                return await make_void_document(session).execute(
                    UUID(clinic.dentist_id), document_id, f"Motivo {index}", RequestContext()
                )

        try:
            return list(
                await asyncio.gather(*(attempt(i) for i in range(10)), return_exceptions=True)
            )
        finally:
            await engine.dispose()

    results = asyncio.run(run())
    voided = [r for r in results if not isinstance(r, BaseException)]
    rejected = [r for r in results if isinstance(r, DomainError)]
    assert len(voided) == 1 and len(rejected) == 9, results
    assert {r.code for r in rejected} == {"document_already_voided"}
    assert run_sql("SELECT void_reason FROM clinical_documents") == [(voided[0].void_reason,)]
    assert run_sql("SELECT count(*) FROM audit_log WHERE action = 'clinical_document_voided'") == [
        (1,)
    ]


@requires_database
def test_odontograma_se_guarda_y_recupera_sin_perder_simbolos(clinic: Clinic) -> None:
    url = f"{API}/patients/{clinic.patient_id}/odontogram"
    assert clinic.client.get(url, headers=clinic.dentist).json() is None
    first = clinic.client.put(url, json={"data": ODONTOGRAM}, headers=clinic.dentist)
    assert first.status_code == 201, first.text
    expected = OdontogramData.model_validate(ODONTOGRAM).model_dump(mode="json")
    assert first.json()["data"] == expected
    changed = {**ODONTOGRAM, "teeth": ODONTOGRAM["teeth"][:2]}
    second = clinic.client.put(
        url, json={"data": changed, "notes": "Control"}, headers=clinic.dentist
    )
    assert second.status_code == 201
    latest = clinic.client.get(url, headers=clinic.dentist).json()
    assert latest["id"] == second.json()["id"] and len(latest["data"]["teeth"]) == 2
    history = clinic.client.get(f"{url}/history", headers=clinic.dentist).json()
    assert [h["id"] for h in history] == [second.json()["id"], first.json()["id"]]
    old = clinic.get(f"/odontogram/versions/{first.json()['id']}").json()
    assert old["data"] == expected
    invalid = clinic.client.put(
        url, json={"data": {"teeth": [{"tooth": 99}]}}, headers=clinic.dentist
    )
    assert invalid.status_code == 422
    assert all("input" not in d for d in invalid.json()["error"]["details"])
    assert clinic.client.get(url, headers=clinic.reception).status_code == 403
    assert clinic.get(f"/periodontogram/versions/{first.json()['id']}").status_code == 404
    assert len(audit("odontogram_recorded")) == 2


@requires_database
def test_periodontograma(clinic: Clinic) -> None:
    url = f"{API}/patients/{clinic.patient_id}/periodontogram"
    assert clinic.client.get(url, headers=clinic.dentist).json() is None
    data = {"teeth": [perio_tooth(16, [3, 4, 6, 2, 2, 2], bleeding=2)]}
    saved = clinic.client.put(url, json={"data": data}, headers=clinic.dentist)
    assert saved.status_code == 201, saved.text
    body = saved.json()
    assert body["summary"]["sites_6mm_or_more"] == 1
    assert body["data"]["teeth"][0]["probing_depth"] == [3, 4, 6, 2, 2, 2]
    assert clinic.client.get(url, headers=clinic.dentist).json()["id"] == body["id"]
    assert len(clinic.client.get(f"{url}/history", headers=clinic.dentist).json()) == 1
    assert clinic.get(f"/periodontogram/versions/{body['id']}").json()["summary"]
    missing = clinic.client.put(
        f"{API}/patients/{body['id']}/periodontogram", json={"data": data}, headers=clinic.dentist
    )
    assert missing.status_code == 404 and error_code(missing) == "patient_not_found"


@requires_database
def test_la_fase_solo_toma_procedimientos_activos(clinic: Clinic) -> None:
    retired = clinic.post("/procedures", {"code": "D9999", "name": "Retirado"}, clinic.admin)
    current = clinic.post("/procedures", {"code": "D1110", "name": "Profilaxis"}, clinic.admin)
    retired_id, current_id = retired.json()["id"], current.json()["id"]
    clinic.client.patch(
        f"{API}/procedures/{retired_id}", json={"active": False}, headers=clinic.admin
    )
    item = {"phase": "Fase 1", "description": "Higiene"}
    refused = clinic.post(
        f"/patients/{clinic.patient_id}/plans",
        {"title": "Plan", "items": [{**item, "procedure_id": retired_id}]},
    )
    assert refused.status_code == 404 and error_code(refused) == "procedure_not_found"
    plan = clinic.post(
        f"/patients/{clinic.patient_id}/plans",
        {"title": "Plan", "items": [{**item, "procedure_id": current_id}]},
    ).json()
    item_url = f"{API}/plans/{plan['id']}/items/{plan['items'][0]['id']}"
    to_retired = clinic.client.patch(
        item_url, json={"procedure_id": retired_id}, headers=clinic.dentist
    )
    assert to_retired.status_code == 404 and error_code(to_retired) == "procedure_not_found"
    assert clinic.get(f"/plans/{plan['id']}").json()["items"][0]["procedure_id"] == current_id
    cleared = clinic.client.patch(item_url, json={"procedure_id": None}, headers=clinic.dentist)
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["items"][0]["procedure_id"] is None


@requires_database
def test_evolucion_con_cita_futura_o_cancelada(clinic: Clinic) -> None:
    url = f"/patients/{clinic.patient_id}/evolutions"
    day = datetime.now(PANAMA).date() + timedelta(days=5)

    def book(hour: int) -> str:
        start = datetime.combine(day, time(hour), tzinfo=PANAMA)
        response = clinic.client.post(
            "/api/v1/agenda/appointments",
            json={
                "patient_id": clinic.patient_id,
                "dentist_id": clinic.dentist_id,
                "starts_at": start.isoformat(),
                "ends_at": (start + timedelta(minutes=30)).isoformat(),
                "reasons": ["Control"],
            },
            headers=clinic.reception,
        )
        assert response.status_code == 201, response.text
        appointment_id: str = response.json()["id"]
        return appointment_id

    future = book(9)
    early = clinic.post(url, clinic.evolution(appointment_id=future))
    assert early.status_code == 409 and error_code(early) == "appointment_not_started"
    cancelled = book(10)
    response = clinic.client.post(
        f"/api/v1/agenda/appointments/{cancelled}/status",
        json={"status": "cancelada", "reason": "El paciente avisó"},
        headers=clinic.reception,
    )
    assert response.status_code == 200, response.text
    run_sql(
        "UPDATE appointments SET starts_at = now() - interval '1 hour', "
        "ends_at = now() - interval '30 minutes' WHERE id = :id",
        id=cancelled,
    )
    late = clinic.post(url, clinic.evolution(appointment_id=cancelled))
    assert late.status_code == 409 and error_code(late) == "invalid_transition"
    assert run_sql("SELECT count(*) FROM evolutions") == [(0,)]

    # Citar una fase sin cambiar su estado, o con el estado que ya tiene, no la toca.
    plan = clinic.post(
        f"/patients/{clinic.patient_id}/plans",
        {"title": "Plan", "items": [{"phase": "Operatoria", "description": "Resina 26"}]},
    ).json()
    item_id = plan["items"][0]["id"]
    for extra in ({}, {"plan_item_status": "propuesto"}):
        signed = clinic.post(url, clinic.evolution(plan_item_id=item_id, **extra))
        assert signed.status_code == 201, signed.text
    item = clinic.get(f"/plans/{plan['id']}").json()["items"][0]
    assert item["status"] == "propuesto" and item["start_date"] is None
    assert audit("treatment_plan_item_updated") == []
