import json
import logging
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import DBAPIError

import app as app_package
from app.main import create_app
from app.shared.config import Settings
from app.shared.errors import STATUS_BY_CODE
from app.shared.logging import JsonFormatter


class _DriverError(Exception):
    def __init__(self, sqlstate: str | None) -> None:
        super().__init__("error del driver")
        self.sqlstate = sqlstate


def build_client(settings: Settings) -> TestClient:
    app = create_app(settings)

    @app.get("/_t/items/{item_id}")
    async def item(item_id: int) -> dict[str, int]:
        return {"id": item_id}

    @app.get("/_t/boom")
    async def boom() -> None:
        raise RuntimeError("detalle-secreto")

    @app.get("/_t/disco")
    async def disco() -> None:
        raise OSError("disco lleno")

    @app.get("/_t/apagado")
    async def apagado() -> None:
        raise DBAPIError("SELECT 1", {}, _DriverError("57P01"))

    @app.get("/_t/conexion-perdida")
    async def conexion_perdida() -> None:
        raise DBAPIError("SELECT 1", {}, _DriverError(None), connection_invalidated=True)

    return TestClient(app, raise_server_exceptions=False)


def test_404_usa_el_formato_unico(unreachable_settings: Settings) -> None:
    with build_client(unreachable_settings) as client:
        response = client.get("/no-existe")
        wrong_method = client.delete("/health")
    body = response.json()
    assert response.status_code == 404
    assert body["error"]["code"] == "http_404"
    assert body["error"]["message"] == "La dirección pedida no existe."
    assert wrong_method.status_code == 405
    assert wrong_method.json()["error"]["message"].startswith("Esa operación no está")
    assert body["error"]["request_id"] == response.headers["x-request-id"]


def test_422_indica_donde_falla_sin_devolver_el_valor(unreachable_settings: Settings) -> None:
    with build_client(unreachable_settings) as client:
        response = client.get("/_t/items/dato-clinico-123")
    body = response.json()
    assert response.status_code == 422
    assert body["error"]["code"] == "validation_error"
    assert body["error"]["details"][0]["loc"] == ["path", "item_id"]
    assert "dato-clinico-123" not in response.text


def test_500_no_filtra_detalles_internos(unreachable_settings: Settings) -> None:
    with build_client(unreachable_settings) as client:
        response = client.get("/_t/boom")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "detalle-secreto" not in response.text


def test_base_caida_responde_503_sin_traza(
    unreachable_settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with build_client(unreachable_settings) as client:
        response = client.post(
            "/api/v1/auth/login", json={"email": "ana@clinica.test", "password": "una-clave-1"}
        )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "database_unavailable"
    assert response.headers["retry-after"] == "5"
    records = [json.loads(line) for line in capsys.readouterr().err.splitlines() if line]
    warnings = [r for r in records if r["message"] == "database_unavailable"]
    assert len(warnings) == 1
    assert "exc_info" not in warnings[0]
    assert not [r for r in records if r["level"] in ("ERROR", "CRITICAL")]


@pytest.mark.parametrize("path", ["/_t/apagado", "/_t/conexion-perdida"])
def test_base_que_se_apaga_o_pierde_la_conexion_es_503(
    unreachable_settings: Settings, path: str
) -> None:
    with build_client(unreachable_settings) as client:
        response = client.get(path)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "database_unavailable"


def test_error_de_disco_sigue_siendo_500(unreachable_settings: Settings) -> None:
    with build_client(unreachable_settings) as client:
        response = client.get("/_t/disco")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "disco lleno" not in response.text


def test_el_id_de_peticion_del_cliente_se_conserva(unreachable_settings: Settings) -> None:
    with build_client(unreachable_settings) as client:
        response = client.get("/health", headers={"X-Request-ID": "abc-123"})
    assert response.headers["x-request-id"] == "abc-123"


def test_el_log_de_acceso_no_incluye_parametros_de_consulta(
    unreachable_settings: Settings,
) -> None:
    records: list[logging.LogRecord] = []

    class Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    with build_client(unreachable_settings) as client:
        logger = logging.getLogger("app.access")
        logger.addHandler(Capture())
        client.get("/health?documento=8-123-456")
    access = [r for r in records if r.getMessage() == "request"]
    assert access, "debe registrarse la petición"
    assert access[0].path == "/health"  # type: ignore[attr-defined]
    assert "8-123-456" not in json.dumps(access[0].__dict__, default=str)


def test_formato_json_de_los_logs() -> None:
    record = logging.LogRecord("app.x", logging.INFO, __file__, 1, "hola %s", ("mundo",), None)
    record.extra_dato = 7
    parsed = json.loads(JsonFormatter().format(record))
    assert parsed["message"] == "hola mundo"
    assert parsed["level"] == "INFO"
    assert parsed["extra_dato"] == 7


def test_cada_codigo_de_error_tiene_su_estado_http() -> None:
    """Un código que falte en ``STATUS_BY_CODE`` sale como 400 genérico sin que nadie lo note."""
    source = "\n".join(path.read_text() for path in Path(app_package.__file__).parent.rglob("*.py"))
    codes = set(re.findall(r'DomainError\(\s*"([a-z_]+)"', source))
    assert codes and codes - set(STATUS_BY_CODE) == set()


def test_422_explica_el_problema_en_espanol(unreachable_settings: Settings) -> None:
    with build_client(unreachable_settings) as client:
        response = client.get("/_t/items/dato-clinico-123")
    detail = response.json()["error"]["details"][0]
    assert detail["msg"] == "Se esperaba un número entero."
