"""La misma batería de pruebas para los dos adaptadores de ``FileStorage``."""

import asyncio
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

from app.shared.config import Settings
from app.shared.ports import FileStorage
from app.shared.storage import (
    LocalFileStorage,
    StorageError,
    StoredFileMissing,
    SupabaseFileStorage,
    UnconfiguredStorage,
    build_storage,
    check_key,
)
from tests.conftest import TEST_JWT_SECRET, UNREACHABLE_DATABASE_URL
from tests.fake_supabase import BASE_URL, SERVICE_KEY, FakeSupabaseStorage

KEY = "patients/7c1e/0001.png"


@pytest.fixture(params=["local", "supabase"])
def storage(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[FileStorage]:
    if request.param == "local":
        yield LocalFileStorage(tmp_path / "uploads")
    else:
        yield SupabaseFileStorage(BASE_URL, SERVICE_KEY, "smileos", FakeSupabaseStorage().client())


def test_guarda_lee_y_borra(storage: FileStorage) -> None:
    async def scenario() -> None:
        await storage.save(KEY, b"\x89PNG datos", "image/png")
        assert await storage.read(KEY) == b"\x89PNG datos"
        with pytest.raises(StorageError):
            await storage.save(KEY, b"otro", "image/png")
        assert await storage.read(KEY) == b"\x89PNG datos"
        await storage.delete(KEY)
        with pytest.raises(StoredFileMissing):
            await storage.read(KEY)
        await storage.delete(KEY)  # borrar lo que no existe no falla

    asyncio.run(scenario())


@pytest.mark.parametrize("key", ["../fuera.png", "/abs.png", "Mayus.png", "a//b", "a/../b", ""])
def test_rechaza_claves_peligrosas(storage: FileStorage, key: str) -> None:
    with pytest.raises(ValueError):
        asyncio.run(storage.save(key, b"x", "image/png"))


def test_clave_valida() -> None:
    assert check_key(KEY) == KEY


def test_supabase_caido_o_rechazando() -> None:
    fake = FakeSupabaseStorage(not_found_status=404)
    storage = SupabaseFileStorage(BASE_URL, SERVICE_KEY, "smileos", fake.client())

    async def scenario() -> None:
        await storage.ensure_bucket()
        await storage.ensure_bucket()  # ya existe: no falla
        assert fake.buckets == {"smileos"}
        with pytest.raises(StoredFileMissing):
            await storage.read(KEY)
        fake.down = True
        with pytest.raises(StorageError):
            await storage.save(KEY, b"x", "image/png")
        fake.down = False
        wrong = SupabaseFileStorage(BASE_URL, "otra-clave", "smileos", fake.client())
        for action in (
            wrong.save(KEY, b"x", "image/png"),
            wrong.read(KEY),
            wrong.delete(KEY),
            wrong.ensure_bucket(),
        ):
            with pytest.raises(StorageError):
                await action

    asyncio.run(scenario())


def test_respuesta_sin_json_es_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, content=b"<html>error</html>")

    storage = SupabaseFileStorage(
        BASE_URL, SERVICE_KEY, "smileos", httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )
    with pytest.raises(StorageError):
        asyncio.run(storage.read(KEY))


def test_disco_sin_permiso(tmp_path: Path) -> None:
    blocked = tmp_path / "bloqueado"
    blocked.write_text("no es una carpeta")
    storage = LocalFileStorage(blocked)
    for action in (storage.save(KEY, b"x", "image/png"), storage.read(KEY), storage.delete(KEY)):
        with pytest.raises(StorageError):
            asyncio.run(action)


def test_configuracion_elige_el_adaptador(tmp_path: Path) -> None:
    common = {
        "database_url": UNREACHABLE_DATABASE_URL,
        "jwt_secret": TEST_JWT_SECRET,
        "_env_file": None,
    }
    local = Settings(storage_local_path=str(tmp_path), **common)  # type: ignore[arg-type]
    client = httpx.AsyncClient()
    assert isinstance(build_storage(local, client), LocalFileStorage)
    cloud = Settings(
        storage_backend="supabase",
        supabase_url=BASE_URL,
        supabase_service_role_key=SERVICE_KEY,
        **common,  # type: ignore[arg-type]
    )
    assert isinstance(build_storage(cloud, client), SupabaseFileStorage)
    incomplete = Settings(storage_backend="supabase", **common)  # type: ignore[arg-type]
    unconfigured = build_storage(incomplete, client)
    assert isinstance(unconfigured, UnconfiguredStorage)
    for action in (
        unconfigured.save(KEY, b"x", "image/png"),
        unconfigured.read(KEY),
        unconfigured.delete(KEY),
    ):
        with pytest.raises(StorageError, match="SUPABASE_URL"):
            asyncio.run(action)
