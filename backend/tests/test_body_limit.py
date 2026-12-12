import uuid
from collections.abc import Iterator

from fastapi.testclient import TestClient

from app.main import create_app
from app.shared.body_limit import JSON_BODY_LIMIT
from app.shared.config import Settings

LOGIN = "/api/v1/auth/login"


def big_json(size: int) -> bytes:
    return b'{"email": "ana@clinica.test", "password": "' + b"x" * size + b'"}'


def test_json_grande_se_rechaza_sin_leerlo(unreachable_settings: Settings) -> None:
    with TestClient(create_app(unreachable_settings)) as client:
        response = client.post(
            LOGIN, content=big_json(JSON_BODY_LIMIT), headers={"content-type": "application/json"}
        )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"
    assert response.headers["x-request-id"]
    assert response.headers["cache-control"] == "no-store"


def test_json_grande_por_partes_tambien_se_corta(unreachable_settings: Settings) -> None:
    def chunks() -> Iterator[bytes]:
        yield b'{"email": "ana@clinica.test", "password": "'
        for _ in range(20):
            yield b"x" * 100_000
        yield b'"}'

    with TestClient(create_app(unreachable_settings)) as client:
        response = client.post(
            LOGIN, content=chunks(), headers={"content-type": "application/json"}
        )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


def test_json_normal_pasa(unreachable_settings: Settings) -> None:
    with TestClient(create_app(unreachable_settings)) as client:
        response = client.post(LOGIN, json={"email": "no-es-un-correo", "password": "corta"})
    assert response.status_code == 422  # llega a la validación de siempre


def test_subida_de_imagen_respeta_max_upload_mb(unreachable_settings: Settings) -> None:
    settings = unreachable_settings.model_copy(update={"max_upload_mb": 2})
    url = f"/api/v1/patients/{uuid.uuid4()}/images"
    with TestClient(create_app(settings)) as client:
        within = client.post(
            url,
            files={"file": ("rx.png", b"x" * (2 * 1024 * 1024), "image/png")},
            data={"kind": "radiografia"},
        )
        over = client.post(
            url,
            files={"file": ("rx.png", b"x" * (4 * 1024 * 1024), "image/png")},
            data={"kind": "radiografia"},
        )
    assert within.status_code == 401  # pasa el límite y la frena la sesión, como siempre
    assert over.status_code == 413
    assert over.json()["error"]["code"] == "payload_too_large"
