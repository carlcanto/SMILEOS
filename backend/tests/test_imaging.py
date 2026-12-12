import asyncio
import hashlib
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.main import create_app
from app.modules.identity.domain.entities import Role
from app.modules.imaging.application.use_cases import ImagingDeps, UploadImage, UploadInput
from app.modules.imaging.domain.entities import (
    Image,
    ImageKind,
    clean_filename,
    detect_content_type,
)
from app.shared.config import Settings
from app.shared.domain import RequestContext
from app.shared.storage import LocalFileStorage, StoredFileMissing, SupabaseFileStorage
from tests.conftest import UserFactory, bearer, login, requires_database, run_sql
from tests.fake_supabase import BASE_URL, SERVICE_KEY, FakeSupabaseStorage

PANAMA = timezone(timedelta(hours=-5))
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x01" * 64
DICOM = b"\x00" * 128 + b"DICM" + b"\x02" * 32


def error_code(response: Any) -> str:
    code: str = response.json()["error"]["code"]
    return code


# ---------------------------------------------------------------- unidades


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (PNG, "image/png"),
        (JPEG, "image/jpeg"),
        (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "image/webp"),
        (b"II*\x00resto", "image/tiff"),
        (b"MM\x00*resto", "image/tiff"),
        (DICOM, "application/dicom"),
        (b"%PDF-1.7", None),
        (b"<svg></svg>", None),
    ],
)
def test_reconoce_el_tipo_por_el_contenido(data: bytes, expected: str | None) -> None:
    assert detect_content_type(data) == expected


def test_limpia_el_nombre_original() -> None:
    assert clean_filename("C:\\Rayos\\pano 2026.jpg") == "pano 2026.jpg"
    assert clean_filename("../../etc/passwd") == "passwd"
    assert clean_filename("a\x00b\nc.png") == "a_b_c.png"
    assert clean_filename("") is None
    assert clean_filename("...") is None
    assert len(clean_filename("x" * 300) or "") == 200


class _FailingRepo:
    async def add(self, image: Image) -> None:
        raise RuntimeError("la base falló")


class _Nothing:
    async def execute(self, patient_id: UUID) -> None:
        return None


def test_si_la_base_falla_el_archivo_no_queda_huerfano(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path)
    deps = ImagingDeps(
        images=_FailingRepo(),  # type: ignore[arg-type]
        patients=_Nothing(),
        appointments=None,  # type: ignore[arg-type]
        storage=storage,
        audit=None,  # type: ignore[arg-type]
        uow=None,  # type: ignore[arg-type]
        clock=type("Clock", (), {"now": staticmethod(lambda: datetime.now(UTC))})(),
        max_bytes=1000,
    )
    data = UploadInput(patient_id=uuid4(), kind=ImageKind.OTRO, content=PNG)
    with pytest.raises(RuntimeError):
        asyncio.run(UploadImage(deps).execute(uuid4(), data, RequestContext()))
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []


# ---------------------------------------------------------------- API, con los dos adaptadores


@dataclass
class Imaging:
    client: TestClient
    admin: dict[str, str]
    reception: dict[str, str]
    dentist: dict[str, str]
    dentist_id: str
    patient_id: str
    fake: FakeSupabaseStorage | None

    def upload(
        self,
        content: bytes = PNG,
        name: str = "pano.png",
        who: dict[str, str] | None = None,
        patient_id: str | None = None,
        **form: Any,
    ) -> Any:
        return self.client.post(
            f"/api/v1/patients/{patient_id or self.patient_id}/images",
            files={"file": (name, content, "application/octet-stream")},
            data={"kind": "radiografia_panoramica", **form},
            headers=who or self.reception,
        )


@pytest.fixture(params=["local", "supabase"])
def imaging(
    request: pytest.FixtureRequest, settings: Settings, make_user: UserFactory
) -> Iterator[Imaging]:
    with TestClient(create_app(settings)) as client:
        fake = None
        if request.param == "supabase":
            fake = FakeSupabaseStorage()
            client.app.state.storage = SupabaseFileStorage(  # type: ignore[attr-defined]
                BASE_URL, SERVICE_KEY, settings.storage_bucket, fake.client()
            )
        make_user()
        admin = bearer(login(client))
        make_user("recepcion@example.com", roles=(Role.RECEPCION,))
        dentist = make_user("doctora@example.com", roles=(Role.ODONTOLOGO,))
        reception = bearer(login(client, "recepcion@example.com"))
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
        yield Imaging(
            client=client,
            admin=admin,
            reception=reception,
            dentist=bearer(login(client, "doctora@example.com")),
            dentist_id=str(dentist.id),
            patient_id=response.json()["patient"]["id"],
            fake=fake,
        )


@requires_database
def test_sube_y_descarga_la_misma_imagen(imaging: Imaging) -> None:
    uploaded = imaging.upload(teeth=["16", "26"], taken_on="2026-12-01", notes=" Control ")
    assert uploaded.status_code == 201, uploaded.text
    image = uploaded.json()
    assert image["content_type"] == "image/png" and image["size_bytes"] == len(PNG)
    assert image["sha256"] == hashlib.sha256(PNG).hexdigest()
    assert image["teeth"] == [16, 26] and image["notes"] == "Control"
    assert image["original_name"] == "pano.png"
    content = imaging.client.get(image["content_url"], headers=imaging.dentist)
    assert content.status_code == 200 and content.content == PNG
    assert content.headers["content-type"] == "image/png"
    assert content.headers["cache-control"] == "private, no-store"
    assert content.headers["x-content-type-options"] == "nosniff"
    assert content.headers["content-disposition"] == f'inline; filename="{image["id"]}.png"'
    # Sin sesión no hay archivo.
    assert imaging.client.get(image["content_url"]).status_code == 401
    # El archivo está donde dice el adaptador, bajo la carpeta del paciente.
    key = run_sql("SELECT storage_key FROM images WHERE id = :id", id=image["id"])[0][0]
    assert key == f"patients/{imaging.patient_id}/{image['id']}.png"
    if imaging.fake is not None:
        assert f"smileos-images/{key}" in imaging.fake.objects
    dicom = imaging.upload(DICOM, "estudio.dcm", kind="tomografia")
    assert dicom.status_code == 201
    download = imaging.client.get(dicom.json()["content_url"], headers=imaging.reception)
    assert download.headers["content-disposition"].startswith("attachment;")
    listed = imaging.client.get(
        f"/api/v1/patients/{imaging.patient_id}/images", headers=imaging.dentist
    ).json()
    assert [i["id"] for i in listed] == [dicom.json()["id"], image["id"]]
    only_x_rays = imaging.client.get(
        f"/api/v1/patients/{imaging.patient_id}/images?kind=tomografia", headers=imaging.dentist
    ).json()
    assert [i["id"] for i in only_x_rays] == [dicom.json()["id"]]
    details = run_sql("SELECT details FROM audit_log WHERE action = 'image_uploaded'")
    assert len(details) == 2 and "pano.png" not in str(details)


@requires_database
def test_rechaza_archivos_no_validos(imaging: Imaging, settings: Settings) -> None:
    pdf = imaging.upload(b"%PDF-1.7 documento", "receta.pdf")
    assert pdf.status_code == 415 and error_code(pdf) == "unsupported_file_type"
    empty = imaging.upload(b"", "vacio.png")
    assert empty.status_code == 422 and error_code(empty) == "empty_file"
    settings.max_upload_mb = 1
    big = imaging.upload(PNG + b"\x00" * (1024 * 1024), "grande.png")
    assert big.status_code == 413 and error_code(big) == "file_too_large"
    teeth = imaging.upload(teeth=["19"])
    assert teeth.status_code == 422 and error_code(teeth) == "invalid_teeth"
    kind = imaging.upload(kind="radiografia_magica")
    assert kind.status_code == 422
    missing = imaging.upload(patient_id=str(uuid4()))
    assert missing.status_code == 404 and error_code(missing) == "patient_not_found"
    # Nada de lo rechazado quedó guardado.
    assert run_sql("SELECT count(*) FROM images") == [(0,)]
    if imaging.fake is not None:
        assert imaging.fake.objects == {}
    else:
        uploads = Path(settings.storage_local_path)
        assert not uploads.exists() or [p for p in uploads.rglob("*") if p.is_file()] == []


@requires_database
def test_imagen_asociada_a_una_cita(imaging: Imaging) -> None:
    day = datetime.now(PANAMA).date() + timedelta(days=2)
    start = datetime.combine(day, time(10), tzinfo=PANAMA)
    appointment = imaging.client.post(
        "/api/v1/agenda/appointments",
        json={
            "patient_id": imaging.patient_id,
            "dentist_id": imaging.dentist_id,
            "starts_at": start.isoformat(),
            "ends_at": (start + timedelta(minutes=30)).isoformat(),
            "reasons": ["Control"],
        },
        headers=imaging.reception,
    ).json()
    linked = imaging.upload(JPEG, "foto.jpg", appointment_id=appointment["id"])
    assert linked.status_code == 201 and linked.json()["appointment_id"] == appointment["id"]
    unknown = imaging.upload(appointment_id=str(uuid4()))
    assert unknown.status_code == 404 and error_code(unknown) == "appointment_not_found"
    other = imaging.client.post(
        "/api/v1/patients",
        json={
            "cedula": "8-999-111",
            "first_name": "Ana",
            "last_name": "Gómez",
            "birth_date": "1985-01-20",
        },
        headers=imaging.reception,
    ).json()["patient"]["id"]
    wrong = imaging.upload(patient_id=other, appointment_id=appointment["id"])
    assert wrong.status_code == 422 and error_code(wrong) == "appointment_patient_mismatch"


@requires_database
def test_editar_y_borrar(imaging: Imaging) -> None:
    image = imaging.upload().json()
    url = f"/api/v1/images/{image['id']}"
    shown = imaging.client.get(url, headers=imaging.dentist)
    assert shown.status_code == 200 and shown.json() == image
    patched = imaging.client.patch(
        url, json={"kind": "radiografia_periapical", "teeth": [36]}, headers=imaging.dentist
    )
    assert patched.status_code == 200
    assert patched.json()["kind"] == "radiografia_periapical" and patched.json()["teeth"] == [36]
    unchanged = imaging.client.patch(url, json={"teeth": [36]}, headers=imaging.dentist)
    assert unchanged.status_code == 200
    blank = imaging.client.patch(url, json={"kind": None}, headers=imaging.dentist)
    assert blank.status_code == 422 and error_code(blank) == "required_field"
    bad = imaging.client.patch(url, json={"teeth": [36, 36]}, headers=imaging.dentist)
    assert bad.status_code == 422 and error_code(bad) == "invalid_teeth"
    denied = imaging.client.post(f"{url}/delete", json={"reason": "x"}, headers=imaging.dentist)
    assert denied.status_code == 403
    deleted = imaging.client.post(
        f"{url}/delete", json={"reason": "Paciente equivocado"}, headers=imaging.admin
    )
    assert deleted.status_code == 204
    assert imaging.client.get(url, headers=imaging.dentist).status_code == 404
    assert imaging.client.get(f"{url}/content", headers=imaging.dentist).status_code == 404
    listed = imaging.client.get(
        f"/api/v1/patients/{imaging.patient_id}/images?include_deleted=true",
        headers=imaging.dentist,
    ).json()
    assert listed[0]["delete_reason"] == "Paciente equivocado"
    assert (
        imaging.client.get(
            f"/api/v1/patients/{imaging.patient_id}/images", headers=imaging.dentist
        ).json()
        == []
    )


@requires_database
def test_soporte_no_ve_imagenes_y_archivo_perdido(imaging: Imaging, make_user: UserFactory) -> None:
    image = imaging.upload().json()
    make_user("soporte@example.com", roles=(Role.SOPORTE,))
    support = bearer(login(imaging.client, "soporte@example.com"))
    assert imaging.client.get(image["content_url"], headers=support).status_code == 403
    # Si alguien borra el archivo por fuera, la API lo dice en vez de fallar.
    key = run_sql("SELECT storage_key FROM images WHERE id = :id", id=image["id"])[0][0]
    storage = imaging.client.app.state.storage  # type: ignore[attr-defined]
    asyncio.run(storage.delete(key)) if imaging.fake is None else imaging.fake.objects.clear()
    lost = imaging.client.get(image["content_url"], headers=imaging.dentist)
    assert lost.status_code == 404 and error_code(lost) == "stored_file_missing"
    with pytest.raises(StoredFileMissing):
        asyncio.run(LocalFileStorage(Path("/nonexistent-smileos")).read(key))


@requires_database
def test_nube_sin_almacenamiento_arranca_y_avisa(
    settings: Settings, make_user: UserFactory
) -> None:
    cloud = settings.model_copy(
        update={
            "storage_backend": "supabase",
            "supabase_url": "http://127.0.0.1:1",
            "supabase_service_role_key": SecretStr(SERVICE_KEY),
        }
    )
    with TestClient(create_app(cloud)) as client:
        make_user()
        headers = bearer(login(client))
        patient = client.post(
            "/api/v1/patients",
            json={
                "cedula": "8-123-456",
                "first_name": "José",
                "last_name": "Pérez",
                "birth_date": "1990-05-12",
            },
            headers=headers,
        ).json()["patient"]["id"]
        response = client.post(
            f"/api/v1/patients/{patient}/images",
            files={"file": ("a.png", PNG, "image/png")},
            data={"kind": "otro"},
            headers=headers,
        )
        assert response.status_code == 503 and error_code(response) == "storage_unavailable"
