"""Registro de lecturas de la ficha clínica con AUDIT_READS (D-06)."""

import ast
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.modules.identity.domain.entities import Role
from app.shared.config import Settings
from tests.conftest import UserFactory, bearer, login, requires_database, run_sql
from tests.test_clinical import ODONTOGRAM, perio_tooth
from tests.test_imaging import PNG
from tests.test_patients import patient_body


@pytest.fixture
def audited(settings: Settings, clean_database: None) -> Iterator[TestClient]:
    with TestClient(create_app(settings.model_copy(update={"audit_reads": True}))) as client:
        yield client


def viewed() -> list[tuple[Any, ...]]:
    return run_sql(
        "SELECT entity_type, entity_id, details, ip FROM audit_log "
        "WHERE action = 'record_viewed' ORDER BY occurred_at"
    )


def new_patient(client: TestClient, headers: dict[str, str]) -> str:
    response = client.post("/api/v1/patients", json=patient_body(first_name="Ana"), headers=headers)
    assert response.status_code == 201, response.text
    patient_id: str = response.json()["patient"]["id"]
    return patient_id


@requires_database
def test_cada_lectura_de_la_ficha_queda_registrada(
    audited: TestClient, make_user: UserFactory
) -> None:
    make_user()
    admin = bearer(login(audited))
    patient_id = new_patient(audited, admin)
    base = f"/api/v1/patients/{patient_id}"
    clinical = f"/api/v1/clinical/patients/{patient_id}"
    for url in (base, f"{base}/history", f"{base}/consents", f"{clinical}/odontogram"):
        assert audited.get(url, headers=admin).status_code == 200, url
    version = audited.put(f"{clinical}/odontogram", json={"data": ODONTOGRAM}, headers=admin)
    assert version.status_code == 201, version.text
    version_id = version.json()["id"]
    assert (
        audited.get(f"/api/v1/clinical/odontogram/versions/{version_id}", headers=admin)
    ).status_code == 200
    image = audited.post(
        f"{base}/images",
        files={"file": ("pano.png", PNG, "application/octet-stream")},
        data={"kind": "radiografia_panoramica"},
        headers=admin,
    )
    assert image.status_code == 201, image.text
    image_id = image.json()["id"]
    assert audited.get(f"{base}/images", headers=admin).status_code == 200
    assert audited.get(f"/api/v1/images/{image_id}", headers=admin).status_code == 200
    assert audited.get(image.json()["content_url"], headers=admin).status_code == 200

    rows = viewed()
    assert {(row[0], row[1]) for row in rows} == {("patient", patient_id)}
    assert [row[2]["resource"] for row in rows] == [
        "patient",
        "history",
        "consents",
        "odontogram",
        "odontogram",
        "images",
        "image",
        "image_content",
    ]
    assert rows[4][2]["record_id"] == version_id
    assert rows[6][2]["record_id"] == image_id and rows[7][2]["record_id"] == image_id
    # Solo nombres de partes e ids: nada del contenido de la ficha.
    assert "Ana" not in str(rows) and "pano" not in str(rows)
    assert all(row[3] for row in rows)


@requires_database
def test_cada_lectura_del_expediente_queda_registrada(
    audited: TestClient, make_user: UserFactory
) -> None:
    make_user()
    admin = bearer(login(audited))
    make_user("doctora@example.com", roles=(Role.ODONTOLOGO,), full_name="Marta Cruz")
    dentist = bearer(login(audited, "doctora@example.com"))
    patient_id = new_patient(audited, admin)
    clinical = "/api/v1/clinical"
    base = f"{clinical}/patients/{patient_id}"

    def create(path: str, body: dict[str, Any]) -> str:
        response = audited.post(f"{base}/{path}", json=body, headers=dentist)
        assert response.status_code == 201, response.text
        created: str = response.json()["id"]
        return created

    plan_id = create("plans", {"title": "Plan", "items": [{"phase": "1", "description": "Resina"}]})
    evolution_id = create(
        "evolutions",
        {
            "findings": "Caries oclusal en 26.",
            "procedure": "Resina en 26.",
            "instructions": "Sin indicaciones.",
            "signature_name": "Dra. Marta Cruz",
            "confirmed": True,
        },
    )
    document_id = create(
        "documents", {"document_type": "receta", "title": "Receta", "content": "Reposo"}
    )
    perio = audited.put(
        f"{base}/periodontogram",
        json={"data": {"teeth": [perio_tooth(16, [3, 3, 3, 3, 3, 3])]}},
        headers=dentist,
    )
    assert perio.status_code == 201, perio.text
    perio_id = perio.json()["id"]
    reads = [
        (f"{base}/plans", "plans", None),
        (f"{clinical}/plans/{plan_id}", "plan", plan_id),
        (f"{base}/evolutions", "evolutions", None),
        (f"{clinical}/evolutions/{evolution_id}", "evolution", evolution_id),
        (f"{base}/documents", "documents", None),
        (f"{clinical}/documents/{document_id}", "document", document_id),
        (f"{base}/odontogram/history", "odontogram_history", None),
        (f"{base}/periodontogram", "periodontogram", None),
        (f"{base}/periodontogram/history", "periodontogram_history", None),
        (f"{clinical}/periodontogram/versions/{perio_id}", "periodontogram", perio_id),
    ]
    for url, _, _ in reads:
        assert audited.get(url, headers=dentist).status_code == 200, url

    rows = viewed()
    assert {(row[0], row[1]) for row in rows} == {("patient", patient_id)}
    assert [(row[2]["resource"], row[2].get("record_id")) for row in rows] == [
        (resource, record_id) for _, resource, record_id in reads
    ]
    # Solo nombres de partes e ids: nada del contenido clínico.
    assert "Caries" not in str(rows) and "Reposo" not in str(rows)


@requires_database
def test_una_lectura_que_falla_no_se_registra(audited: TestClient, make_user: UserFactory) -> None:
    make_user()
    admin = bearer(login(audited))
    assert audited.get(f"/api/v1/patients/{uuid4()}", headers=admin).status_code == 404
    assert audited.get(f"/api/v1/clinical/evolutions/{uuid4()}", headers=admin).status_code == 404
    assert viewed() == []


@requires_database
def test_sin_audit_reads_no_se_registran_lecturas(
    client: TestClient, make_user: UserFactory
) -> None:
    make_user()
    admin = bearer(login(client))
    patient_id = new_patient(client, admin)
    assert client.get(f"/api/v1/patients/{patient_id}", headers=admin).status_code == 200
    assert viewed() == []


# Consultas de la ficha que no se registran: el listado y la búsqueda de pacientes (solo
# nombres y cédulas para encontrar a alguien) y el catálogo de procedimientos.
UNAUDITED_READS = {("patients", ""), ("clinical", "/procedures")}
AUDITED_MODULES = ("patients", "clinical", "imaging")


def test_toda_consulta_nueva_de_la_ficha_se_registra() -> None:
    """Revisa el código de los routers: un GET nuevo de la ficha sin ``ReadAuditDep`` falla
    aquí, salvo que se agregue a propósito a ``UNAUDITED_READS``."""
    modules = Path(__file__).resolve().parents[1] / "app" / "modules"
    missing, seen = [], 0
    for module in AUDITED_MODULES:
        tree = ast.parse((modules / module / "api" / "router.py").read_text(encoding="utf-8"))
        for node in tree.body:
            if not isinstance(node, ast.AsyncFunctionDef | ast.FunctionDef):
                continue
            for decorator in node.decorator_list:
                if not (
                    isinstance(decorator, ast.Call)
                    and isinstance(decorator.func, ast.Attribute)
                    and decorator.func.attr == "get"
                ):
                    continue
                path = ast.literal_eval(decorator.args[0])
                if (module, path) in UNAUDITED_READS:
                    continue
                seen += 1
                annotations = [ast.unparse(a.annotation) for a in node.args.args if a.annotation]
                if "ReadAuditDep" not in annotations:
                    missing.append((module, path))
    assert seen >= 18
    assert missing == []
