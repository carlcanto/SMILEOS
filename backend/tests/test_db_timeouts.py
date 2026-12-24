import asyncio
import socket
import threading
import time
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import create_app
from app.shared.config import Settings
from app.shared.db import create_engine
from app.shared.errors import is_database_unavailable
from tests.conftest import TEST_DATABASE_URL, requires_database


@pytest.fixture
def silent_database() -> Iterator[str]:
    """Un puerto que acepta la conexión y nunca contesta, como una base colgada."""
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(16)
    accepted: list[socket.socket] = []
    stop = threading.Event()

    def accept() -> None:
        server.settimeout(0.1)
        while not stop.is_set():
            try:
                accepted.append(server.accept()[0])
            except TimeoutError:
                continue

    thread = threading.Thread(target=accept, daemon=True)
    thread.start()
    port = server.getsockname()[1]
    yield f"postgresql+asyncpg://smileos:x@127.0.0.1:{port}/none"
    stop.set()
    thread.join()
    for connection in accepted:
        connection.close()
    server.close()


def test_base_que_no_contesta_da_503_sin_esperar_un_minuto(
    unreachable_settings: Settings, silent_database: str
) -> None:
    settings = unreachable_settings.model_copy(
        update={"database_url": silent_database, "database_connect_timeout_seconds": 0.5}
    )
    with TestClient(create_app(settings)) as client:
        started = time.monotonic()
        response = client.post(
            "/api/v1/auth/login", json={"email": "ana@clinica.test", "password": "una-clave-1"}
        )
        elapsed = time.monotonic() - started
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "database_unavailable"
    assert elapsed < 5


@requires_database
def test_consulta_colgada_se_corta_y_cuenta_como_base_no_disponible() -> None:
    assert TEST_DATABASE_URL is not None

    async def scenario() -> BaseException:
        engine = create_engine(TEST_DATABASE_URL, command_timeout=0.3)
        try:
            async with engine.connect() as connection:
                await connection.execute(text("SELECT pg_sleep(3)"))
        except Exception as error:
            return error
        finally:
            await engine.dispose()
        raise AssertionError("la consulta no se cortó")

    started = time.monotonic()
    error = asyncio.run(scenario())
    assert time.monotonic() - started < 2.5
    assert is_database_unavailable(error)


def test_los_tiempos_de_espera_se_configuran(unreachable_settings: Settings) -> None:
    assert unreachable_settings.database_connect_timeout_seconds == 10
    assert unreachable_settings.database_command_timeout_seconds == 30
    with pytest.raises(ValueError):
        Settings(
            database_url="postgresql://x/y",
            jwt_secret="x" * 32,
            database_command_timeout_seconds=0,
            _env_file=None,
        )
