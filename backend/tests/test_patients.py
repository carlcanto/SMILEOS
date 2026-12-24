import asyncio
from datetime import date, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.modules.identity.domain.entities import Role
from app.modules.patients import composition as patients_composition
from app.modules.patients.api import router as patients_router
from app.modules.patients.composition import make_register_patient
from app.modules.patients.domain.entities import age_on
from app.shared.db import create_engine, create_session_factory
from app.shared.domain import DomainError, RequestContext
from app.shared.search import compact_search_term, normalize_search_text
from tests.conftest import (
    TEST_DATABASE_URL,
    UserFactory,
    bearer,
    login,
    requires_database,
    run_sql,
)
from tests.test_clinic_time import NightClock

API = "/api/v1/patients"


def patient_body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "cedula": "8-123-456",
        "first_name": "José",
        "last_name": "Pérez Núñez",
        "birth_date": "1990-05-12",
        "sex": "masculino",
        "phone": "6000-1234",
        "email": "",  # el frontend manda "" en los campos vacíos
        "province": "Veraguas",
    }
    body.update(overrides)
    return body


def staff(
    client: TestClient, make_user: UserFactory, role: Role = Role.RECEPCION
) -> dict[str, str]:
    email = f"{role.value}@example.com"
    make_user(email, roles=(role,))
    return bearer(login(client, email))


def create(client: TestClient, headers: dict[str, str], **overrides: Any) -> dict[str, Any]:
    response = client.post(API, json=patient_body(**overrides), headers=headers)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


# --- reglas puras del dominio ---------------------------------------------------------------------


def test_la_palabra_buscada_se_compara_sin_signos() -> None:
    assert compact_search_term("8-123-456") == "8123456"
    assert compact_search_term("o\u2019neil") == "oneil"
    assert compact_search_term("pe.12") == "pe12"
    assert compact_search_term("---") == ""


def test_el_texto_de_busqueda_ignora_tildes_y_mayusculas() -> None:
    assert normalize_search_text("JOSÉ", None, " Pérez  Núñez ") == "jose perez nunez"


def test_la_edad_cuenta_si_ya_paso_el_cumpleanos() -> None:
    assert age_on(date(2000, 6, 15), date(2018, 6, 14)) == 17
    assert age_on(date(2000, 6, 15), date(2018, 6, 15)) == 18


# --- control de acceso ----------------------------------------------------------------------------


@requires_database
def test_sin_sesion_no_hay_acceso_a_pacientes(client: TestClient) -> None:
    assert client.get(API).status_code == 401
    assert client.post(API, json=patient_body()).status_code == 401


@requires_database
def test_soporte_no_ve_datos_clinicos(client: TestClient, make_user: UserFactory) -> None:
    headers = staff(client, make_user, Role.SOPORTE)
    for response in (
        client.get(API, headers=headers),
        client.post(API, json=patient_body(), headers=headers),
        client.get(f"{API}/{uuid4()}", headers=headers),
    ):
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "forbidden"


@requires_database
@pytest.mark.parametrize("role", [Role.RECEPCION, Role.ODONTOLOGO, Role.ADMIN])
def test_el_personal_clinico_registra_pacientes(
    client: TestClient, make_user: UserFactory, role: Role
) -> None:
    headers = staff(client, make_user, role)
    body = create(client, headers)
    assert body["patient"]["full_name"] == "José Pérez Núñez"


@requires_database
@pytest.mark.parametrize("role", [Role.RECEPCION, Role.ODONTOLOGO])
def test_solo_el_administrador_borra_y_restaura(
    client: TestClient, make_user: UserFactory, role: Role
) -> None:
    headers = staff(client, make_user, role)
    patient_id = create(client, headers)["patient"]["id"]
    assert client.delete(f"{API}/{patient_id}", headers=headers).status_code == 403
    assert client.post(f"{API}/{patient_id}/restore", headers=headers).status_code == 403
    response = client.get(API, params={"include_deleted": True}, headers=headers)
    assert response.status_code == 403


# --- alta -----------------------------------------------------------------------------------------


@requires_database
def test_alta_completa_en_una_transaccion(client: TestClient, make_user: UserFactory) -> None:
    headers = staff(client, make_user)
    body = create(
        client,
        headers,
        history={
            "conditions": ["diabetes", "asma", "diabetes"],
            "has_allergies": True,
            "allergy_description": "Penicilina",
            "had_extractions": False,
        },
        consents=[
            {"consent_type": "datos", "accepted": True, "accepted_on": "2026-12-01"},
            {"consent_type": "odontologico", "accepted": True},
        ],
    )
    patient = body["patient"]
    assert patient["record_number"] >= 1
    assert patient["email"] is None
    assert patient["status"] == "activo" and patient["patient_type"] == "nuevo"
    assert body["history"]["conditions"] == ["diabetes", "asma"]
    assert body["history"]["had_extractions"] is False
    assert body["history"]["has_disease"] is None
    assert set(body["consents"]["current"]) == {"datos", "odontologico"}
    assert body["is_minor"] is False

    rows = run_sql(
        "SELECT action, details FROM audit_log WHERE entity_type = 'patient' AND entity_id = :id",
        id=patient["id"],
    )
    assert rows == [
        ("patient_created", {"with_history": True, "consents": ["datos", "odontologico"]})
    ]


@requires_database
def test_la_misma_cedula_escrita_distinto_no_crea_otro_paciente(
    client: TestClient, make_user: UserFactory
) -> None:
    headers = staff(client, make_user)
    patient = create(client, headers, cedula=" pe - 12 - 345 ")["patient"]
    assert patient["cedula"] == "PE-12-345"
    for written in ("PE-12-345", "pe-12-345", "Pe -12- 345"):
        response = client.post(
            API, json=patient_body(first_name="Otro", cedula=written), headers=headers
        )
        assert response.status_code == 409, written
        assert response.json()["error"]["code"] == "cedula_already_exists"
    found = client.get(API, params={"q": "pe-12-345"}, headers=headers).json()
    assert [item["id"] for item in found["items"]] == [patient["id"]]


def register_at_once(actor: UUID, cedulas: list[str]) -> list[Any]:
    """Registra un paciente por cédula, todos a la vez, cada uno en su propia sesión."""
    assert TEST_DATABASE_URL is not None
    database_url = TEST_DATABASE_URL

    async def run() -> list[Any]:
        engine = create_engine(database_url)
        factory = create_session_factory(engine)

        async def attempt(index: int, cedula: str) -> Any:
            async with factory() as session:
                data = {
                    "cedula": cedula,
                    "first_name": f"Paciente {index}",
                    "last_name": "Simultáneo",
                    "birth_date": date(1990, 1, 1),
                }
                return await make_register_patient(session).execute(
                    actor, data=data, history=None, consents=[], ctx=RequestContext()
                )

        try:
            return list(
                await asyncio.gather(
                    *(attempt(i, cedula) for i, cedula in enumerate(cedulas)),
                    return_exceptions=True,
                )
            )
        finally:
            await engine.dispose()

    return asyncio.run(run())


@requires_database
def test_seis_altas_a_la_vez_con_la_misma_cedula_dejan_una_ficha(
    client: TestClient, make_user: UserFactory
) -> None:
    staff(client, make_user)
    actor = run_sql("SELECT id FROM users WHERE email = 'recepcion@example.com'")[0][0]
    results = register_at_once(actor, ["9-999-999"] * 6)
    failures = [r for r in results if isinstance(r, BaseException)]
    assert len(failures) == 5
    assert all(isinstance(f, DomainError) and f.code == "cedula_already_exists" for f in failures)
    assert run_sql("SELECT count(*) FROM patients WHERE cedula = '9-999-999'") == [(1,)]


@requires_database
def test_altas_a_la_vez_reciben_numeros_de_expediente_distintos(
    client: TestClient, make_user: UserFactory
) -> None:
    staff(client, make_user)
    actor = run_sql("SELECT id FROM users WHERE email = 'recepcion@example.com'")[0][0]
    results = register_at_once(actor, [f"7-700-{i}" for i in range(8)])
    assert not [r for r in results if isinstance(r, BaseException)]
    numbers = [r.patient.record_number for r in results]
    assert len(set(numbers)) == 8


@requires_database
def test_los_numeros_de_expediente_son_correlativos(
    client: TestClient, make_user: UserFactory
) -> None:
    headers = staff(client, make_user)
    first = create(client, headers, cedula="1-1-1")["patient"]["record_number"]
    second = create(client, headers, cedula="1-1-2")["patient"]["record_number"]
    assert second == first + 1


@requires_database
def test_la_cedula_no_se_repite(client: TestClient, make_user: UserFactory) -> None:
    headers = staff(client, make_user)
    create(client, headers)
    response = client.post(API, json=patient_body(first_name="Otro"), headers=headers)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "cedula_already_exists"
    # La transacción fallida no dejó nada a medias.
    assert run_sql("SELECT count(*) FROM patients") == [(1,)]


@requires_database
def test_un_menor_se_marca_como_tal(client: TestClient, make_user: UserFactory) -> None:
    headers = staff(client, make_user)
    birth = date.today().replace(year=date.today().year - 10)
    assert create(client, headers, birth_date=birth.isoformat())["is_minor"] is True


@requires_database
@pytest.mark.parametrize(
    ("overrides", "where"),
    [
        ({"cedula": "   "}, "cedula"),
        ({"first_name": ""}, "first_name"),
        ({"birth_date": "no-es-fecha"}, "birth_date"),
        ({"sex": "x"}, "sex"),
        ({"history": {"conditions": ["inventada"]}}, "history"),
        (
            {
                "consents": [
                    {"consent_type": "datos", "accepted": True},
                    {"consent_type": "datos", "accepted": False},
                ]
            },
            "consents",
        ),
    ],
)
def test_validaciones_del_alta_no_devuelven_el_valor(
    client: TestClient, make_user: UserFactory, overrides: dict[str, Any], where: str
) -> None:
    headers = staff(client, make_user)
    response = client.post(API, json=patient_body(**overrides), headers=headers)
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert any(where in detail["loc"] for detail in error["details"])
    assert "input" not in str(error["details"])


@requires_database
def test_de_noche_la_fecha_es_la_de_la_clinica(
    client: TestClient, make_user: UserFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A las 9 de la noche en Panamá ya es mañana en UTC: el consentimiento se fecha hoy y
    una fecha de nacimiento de mañana sigue siendo futura."""
    headers = staff(client, make_user)
    monkeypatch.setattr(patients_composition, "_CLOCK", NightClock())
    monkeypatch.setattr(patients_router, "_clock", NightClock())
    created = client.post(
        API,
        json=patient_body(consents=[{"consent_type": "datos", "accepted": True}]),
        headers=headers,
    )
    assert created.status_code == 201, created.text
    assert created.json()["consents"]["history"][0]["accepted_on"] == "2026-12-11"
    future = client.post(API, json=patient_body(birth_date="2026-12-12"), headers=headers)
    assert future.status_code == 422
    assert future.json()["error"]["code"] == "invalid_birth_date"


@requires_database
def test_no_se_acepta_una_fecha_de_nacimiento_futura(
    client: TestClient, make_user: UserFactory
) -> None:
    headers = staff(client, make_user)
    tomorrow = (date.today() + timedelta(days=2)).isoformat()
    response = client.post(API, json=patient_body(birth_date=tomorrow), headers=headers)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_birth_date"
    response = client.post(
        API,
        json=patient_body(
            consents=[{"consent_type": "datos", "accepted": True, "accepted_on": tomorrow}]
        ),
        headers=headers,
    )
    assert response.json()["error"]["code"] == "invalid_consent_date"


# --- búsqueda -------------------------------------------------------------------------------------


@requires_database
def test_busqueda_sin_tildes_por_nombre_cedula_o_telefono(
    client: TestClient, make_user: UserFactory
) -> None:
    headers = staff(client, make_user)
    create(client, headers)
    create(client, headers, cedula="8-999-1", first_name="Ana", last_name="Martínez", phone="6111")

    def found(q: str) -> list[str]:
        response = client.get(API, params={"q": q}, headers=headers)
        assert response.status_code == 200
        return [item["cedula"] for item in response.json()["items"]]

    assert found("jose perez") == ["8-123-456"]
    assert found("NUÑEZ") == ["8-123-456"]
    assert found("8-999") == ["8-999-1"]
    assert found("6111") == ["8-999-1"]
    assert found("100%_") == []
    assert sorted(found("")) == ["8-123-456", "8-999-1"]


@requires_database
def test_busqueda_sin_guiones_ni_apostrofos(client: TestClient, make_user: UserFactory) -> None:
    headers = staff(client, make_user)
    create(client, headers)
    create(
        client,
        headers,
        cedula="8-777-12",
        first_name="Liam",
        last_name="O\u2019Neil",
        phone="6123-4567",
    )

    def found(q: str) -> list[str]:
        response = client.get(API, params={"q": q}, headers=headers)
        assert response.status_code == 200
        return [item["cedula"] for item in response.json()["items"]]

    assert found("877712") == ["8-777-12"]
    assert found("8.777.12") == ["8-777-12"]
    assert found("61234567") == ["8-777-12"]
    assert found("o'neil") == ["8-777-12"]
    assert found("oneil liam") == ["8-777-12"]
    assert found("8123456") == ["8-123-456"]
    assert found("8-123-456") == ["8-123-456"]


@requires_database
def test_busqueda_paginada_y_por_estado(client: TestClient, make_user: UserFactory) -> None:
    headers = staff(client, make_user)
    for n in range(5):
        create(client, headers, cedula=f"2-2-{n}", last_name=f"Apellido{n}")
    create(client, headers, cedula="3-3-3", status="inactivo")
    page = client.get(API, params={"per_page": 2, "page": 2}, headers=headers).json()
    assert page["total"] == 6 and len(page["items"]) == 2 and page["page"] == 2
    inactive = client.get(API, params={"status": "inactivo"}, headers=headers).json()
    assert [item["cedula"] for item in inactive["items"]] == ["3-3-3"]


# --- edición, borrado lógico y restauración -------------------------------------------------


@requires_database
def test_editar_audita_solo_los_nombres_de_campo(
    client: TestClient, make_user: UserFactory
) -> None:
    headers = staff(client, make_user)
    patient_id = create(client, headers)["patient"]["id"]
    response = client.patch(
        f"{API}/{patient_id}",
        json={"phone": "6999-0000", "address": "Santiago", "first_name": "José"},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["phone"] == "6999-0000"
    assert response.json()["updated_at"] is not None
    rows = run_sql(
        "SELECT details FROM audit_log WHERE action = 'patient_updated' AND entity_id = :id",
        id=patient_id,
    )
    assert rows == [({"changed": ["address", "phone"]},)]
    # La búsqueda usa el teléfono nuevo.
    found = client.get(API, params={"q": "6999"}, headers=headers).json()
    assert found["total"] == 1


@requires_database
def test_editar_sin_cambios_no_audita_y_los_obligatorios_no_se_vacian(
    client: TestClient, make_user: UserFactory
) -> None:
    headers = staff(client, make_user)
    patient_id = create(client, headers)["patient"]["id"]
    assert (
        client.patch(
            f"{API}/{patient_id}", json={"phone": "6000-1234"}, headers=headers
        ).status_code
        == 200
    )
    for field in ("first_name", "status", "patient_type", "birth_date"):
        response = client.patch(f"{API}/{patient_id}", json={field: None}, headers=headers)
        assert response.status_code == 422, field
        assert response.json()["error"]["code"] == "required_field"
        assert "_" not in response.json()["error"]["message"], field
    blank = client.patch(f"{API}/{patient_id}", json={"first_name": None}, headers=headers)
    assert blank.json()["error"]["message"] == "El campo «nombre» no puede quedar vacío."
    future = (date.today() + timedelta(days=3)).isoformat()
    response = client.patch(f"{API}/{patient_id}", json={"birth_date": future}, headers=headers)
    assert response.json()["error"]["code"] == "invalid_birth_date"
    assert run_sql("SELECT count(*) FROM audit_log WHERE action = 'patient_updated'") == [(0,)]


@requires_database
def test_texto_con_caracter_nulo_y_pagina_enorme_son_422(
    client: TestClient, make_user: UserFactory
) -> None:
    headers = staff(client, make_user)
    patient_id = create(client, headers)["patient"]["id"]
    response = client.patch(f"{API}/{patient_id}", json={"occupation": "a\u0000b"}, headers=headers)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_characters"
    assert "a\u0000b" not in response.text
    search = client.get(API, params={"q": "a\u0000b"}, headers=headers)
    assert search.status_code == 422
    huge = client.get(API, params={"page": 2**63}, headers=headers)
    assert huge.status_code == 422 and huge.json()["error"]["code"] == "validation_error"


@requires_database
def test_cambiar_a_una_cedula_ocupada_es_conflicto(
    client: TestClient, make_user: UserFactory
) -> None:
    headers = staff(client, make_user)
    create(client, headers, cedula="4-4-4")
    other = create(client, headers, cedula="5-5-5")["patient"]["id"]
    response = client.patch(f"{API}/{other}", json={"cedula": "4-4-4"}, headers=headers)
    assert response.status_code == 409


@requires_database
def test_borrado_logico_oculta_la_ficha_y_libera_la_cedula(
    client: TestClient, make_user: UserFactory
) -> None:
    clinic = staff(client, make_user)
    admin = staff(client, make_user, Role.ADMIN)
    patient_id = create(client, clinic)["patient"]["id"]

    assert client.delete(f"{API}/{patient_id}", headers=admin).status_code == 204
    assert client.delete(f"{API}/{patient_id}", headers=admin).status_code == 404
    assert client.get(f"{API}/{patient_id}", headers=clinic).status_code == 404
    assert client.get(API, headers=clinic).json()["total"] == 0
    assert (
        client.patch(f"{API}/{patient_id}", json={"phone": "1"}, headers=clinic).status_code == 404
    )
    # El administrador la sigue viendo, marcada como borrada.
    detail = client.get(f"{API}/{patient_id}", headers=admin).json()
    assert detail["patient"]["deleted_at"] is not None
    listing = client.get(API, params={"include_deleted": True}, headers=admin).json()
    assert listing["total"] == 1
    # La fila sigue en la base.
    assert run_sql("SELECT count(*) FROM patients WHERE deleted_at IS NOT NULL") == [(1,)]

    # Otra persona puede registrarse con la misma cédula; entonces restaurar choca.
    create(client, clinic, first_name="Homónimo")
    response = client.post(f"{API}/{patient_id}/restore", headers=admin)
    assert response.status_code == 409


@requires_database
def test_restaurar_devuelve_la_ficha(client: TestClient, make_user: UserFactory) -> None:
    clinic = staff(client, make_user)
    admin = staff(client, make_user, Role.ADMIN)
    patient_id = create(client, clinic)["patient"]["id"]
    client.delete(f"{API}/{patient_id}", headers=admin)
    response = client.post(f"{API}/{patient_id}/restore", headers=admin)
    assert response.status_code == 200 and response.json()["deleted_at"] is None
    assert client.post(f"{API}/{patient_id}/restore", headers=admin).status_code == 200
    assert client.post(f"{API}/{uuid4()}/restore", headers=admin).status_code == 404
    actions = run_sql(
        "SELECT action FROM audit_log WHERE entity_id = :id ORDER BY occurred_at", id=patient_id
    )
    assert [row[0] for row in actions] == ["patient_created", "patient_deleted", "patient_restored"]


# --- antecedentes y consentimientos ------------------------------------------------------------


@requires_database
def test_antecedentes_se_crean_y_actualizan_por_partes(
    client: TestClient, make_user: UserFactory
) -> None:
    headers = staff(client, make_user, Role.ODONTOLOGO)
    patient_id = create(client, headers)["patient"]["id"]
    assert client.get(f"{API}/{patient_id}/history", headers=headers).json() is None

    first = client.put(
        f"{API}/{patient_id}/history",
        json={"takes_medication": True, "medications": "Metformina"},
        headers=headers,
    )
    assert first.status_code == 200 and first.json()["medications"] == "Metformina"
    second = client.put(
        f"{API}/{patient_id}/history", json={"has_dental_pain": True}, headers=headers
    ).json()
    assert second["medications"] == "Metformina" and second["has_dental_pain"] is True
    # Repetir lo mismo no genera auditoría.
    client.put(f"{API}/{patient_id}/history", json={"has_dental_pain": True}, headers=headers)
    rows = run_sql("SELECT details FROM audit_log WHERE action = 'patient_history_updated'")
    assert rows == [
        ({"changed": ["medications", "takes_medication"]},),
        ({"changed": ["has_dental_pain"]},),
    ]
    assert client.put(f"{API}/{uuid4()}/history", json={}, headers=headers).status_code == 404


@requires_database
def test_consentimientos_guardan_historia_y_el_vigente(
    client: TestClient, make_user: UserFactory
) -> None:
    headers = staff(client, make_user)
    patient_id = create(client, headers, consents=[{"consent_type": "datos", "accepted": True}])[
        "patient"
    ]["id"]
    response = client.post(
        f"{API}/{patient_id}/consents",
        json={"consents": [{"consent_type": "datos", "accepted": False, "notes": "Revoca"}]},
        headers=headers,
    )
    assert response.status_code == 201
    consents = client.get(f"{API}/{patient_id}/consents", headers=headers).json()
    assert consents["current"]["datos"]["accepted"] is False
    assert [c["accepted"] for c in consents["history"]] == [False, True]
    rows = run_sql("SELECT details FROM audit_log WHERE action = 'patient_consent_recorded'")
    assert rows == [({"consents": [{"type": "datos", "accepted": False}]},)]
    empty = client.post(f"{API}/{patient_id}/consents", json={"consents": []}, headers=headers)
    assert empty.status_code == 422


@requires_database
def test_ficha_inexistente(client: TestClient, make_user: UserFactory) -> None:
    headers = staff(client, make_user)
    for response in (
        client.get(f"{API}/{uuid4()}", headers=headers),
        client.get(f"{API}/{uuid4()}/consents", headers=headers),
        client.get(f"{API}/{uuid4()}/history", headers=headers),
    ):
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "patient_not_found"
