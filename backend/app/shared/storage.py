"""Adaptadores del puerto ``FileStorage``: disco local (clínica) y Supabase Storage (nube).

Los dos se comportan igual ante el negocio; ``tests/test_storage.py`` les pasa la misma
batería de pruebas. Ninguno escribe en los registros el contenido ni la clave completa.
"""

import asyncio
import logging
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import quote

import httpx

from app.shared.config import Settings
from app.shared.domain import DomainError
from app.shared.ports import FileStorage

logger = logging.getLogger("app.storage")

# Claves generadas por la aplicación: minúsculas, dígitos, guiones, puntos y barras.
_KEY = re.compile(r"^[a-z0-9][a-z0-9_.\-]*(/[a-z0-9][a-z0-9_.\-]*)*$")


class StorageError(DomainError):
    def __init__(self, message: str = "El almacenamiento de archivos no respondió.") -> None:
        super().__init__("storage_unavailable", message)


class StoredFileMissing(DomainError):
    def __init__(self) -> None:
        super().__init__("stored_file_missing", "El archivo ya no está en el almacenamiento.")


def check_key(key: str) -> str:
    if not _KEY.fullmatch(key) or ".." in key or len(key) > 300:
        raise ValueError("Clave de archivo no válida")
    return key


# ---------------------------------------------------------------- disco local


class LocalFileStorage:
    """Guarda cada archivo bajo ``base``. La escritura es atómica (archivo temporal y
    renombrado) y nunca reemplaza uno existente."""

    def __init__(self, base: str | Path) -> None:
        self._base = Path(base)

    def _path(self, key: str) -> Path:
        return self._base / check_key(key)

    def _write(self, path: Path, content: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            raise StorageError("Ya existe un archivo con esa clave.")
        descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".subida-")
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.link(temporary, path)  # falla si otro proceso creó el archivo antes
        except FileExistsError as error:
            raise StorageError("Ya existe un archivo con esa clave.") from error
        finally:
            os.unlink(temporary)

    async def save(self, key: str, content: bytes, content_type: str) -> None:
        path = self._path(key)
        try:
            await asyncio.to_thread(self._write, path, content)
        except OSError as error:
            logger.error("storage_write_failed", extra={"backend": "local"})
            raise StorageError() from error

    async def read(self, key: str) -> bytes:
        path = self._path(key)
        try:
            return await asyncio.to_thread(path.read_bytes)
        except FileNotFoundError as error:
            raise StoredFileMissing() from error
        except OSError as error:
            logger.error("storage_read_failed", extra={"backend": "local"})
            raise StorageError() from error

    async def delete(self, key: str) -> None:
        path = self._path(key)
        try:
            await asyncio.to_thread(path.unlink, missing_ok=True)
        except OSError as error:
            logger.error("storage_delete_failed", extra={"backend": "local"})
            raise StorageError() from error


# ---------------------------------------------------------------- Supabase Storage


class SupabaseFileStorage:
    """Usa la API REST de Supabase Storage con la clave de servicio, en un bucket
    privado: los archivos solo salen a través de la API de SmileOS, que exige sesión."""

    def __init__(
        self, base_url: str, service_key: str, bucket: str, client: httpx.AsyncClient
    ) -> None:
        self._root = base_url.rstrip("/") + "/storage/v1"
        self._bucket = bucket
        self._client = client
        self._headers = {"Authorization": f"Bearer {service_key}", "apikey": service_key}

    def _url(self, key: str) -> str:
        return f"{self._root}/object/{quote(self._bucket)}/{check_key(key)}"

    async def _send(
        self,
        method: str,
        url: str,
        *,
        content: bytes | None = None,
        json: dict[str, object] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        try:
            return await self._client.request(
                method,
                url,
                content=content,
                json=json,
                headers={**self._headers, **(headers or {})},
            )
        except httpx.HTTPError as error:
            logger.error("storage_request_failed", extra={"backend": "supabase"})
            raise StorageError() from error

    def _fail(self, response: httpx.Response, action: str) -> StorageError:
        logger.error(
            "storage_request_rejected",
            extra={"backend": "supabase", "action": action, "status": response.status_code},
        )
        return StorageError()

    async def ensure_bucket(self) -> None:
        """Crea el bucket privado si no existe (lo usa el arranque de la API)."""
        response = await self._send(
            "POST",
            f"{self._root}/bucket",
            json={"id": self._bucket, "name": self._bucket, "public": False},
        )
        if response.status_code == 200 or _already_exists(response):
            return
        raise self._fail(response, "create_bucket")

    async def save(self, key: str, content: bytes, content_type: str) -> None:
        response = await self._send(
            "POST",
            self._url(key),
            content=content,
            headers={"Content-Type": content_type, "x-upsert": "false"},
        )
        if response.status_code != 200:
            raise self._fail(response, "upload")

    async def read(self, key: str) -> bytes:
        response = await self._send("GET", self._url(key))
        if response.status_code == 200:
            return response.content
        if _not_found(response):
            raise StoredFileMissing()
        raise self._fail(response, "download")

    async def delete(self, key: str) -> None:
        response = await self._send("DELETE", self._url(key))
        if response.status_code != 200 and not _not_found(response):
            raise self._fail(response, "delete")


def _error_text(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return ""
    if not isinstance(body, dict):
        return ""
    return " ".join(str(body.get(field, "")) for field in ("error", "statusCode", "message"))


def _not_found(response: httpx.Response) -> bool:
    # Supabase responde 404, o 400 con "not_found" según la versión.
    return response.status_code == 404 or (
        response.status_code == 400 and "not_found" in _error_text(response).lower()
    )


def _already_exists(response: httpx.Response) -> bool:
    text = _error_text(response).lower()
    return response.status_code == 409 or "already exists" in text or "duplicate" in text


# ---------------------------------------------------------------- selección por configuración


class UnconfiguredStorage:
    """``STORAGE_BACKEND=supabase`` sin ``SUPABASE_URL`` o sin la clave de servicio. La API
    arranca igual (el resto del sistema funciona) y cada operación con archivos responde
    503 con un mensaje claro."""

    def _error(self) -> StorageError:
        return StorageError(
            "El almacenamiento de archivos no está configurado (SUPABASE_URL y "
            "SUPABASE_SERVICE_ROLE_KEY)."
        )

    async def save(self, key: str, content: bytes, content_type: str) -> None:
        raise self._error()

    async def read(self, key: str) -> bytes:
        raise self._error()

    async def delete(self, key: str) -> None:
        raise self._error()


def build_storage(settings: Settings, client: httpx.AsyncClient) -> FileStorage:
    if settings.storage_backend == "supabase":
        if not (settings.supabase_url and settings.supabase_service_role_key):
            logger.error("storage_not_configured", extra={"backend": "supabase"})
            return UnconfiguredStorage()
        return SupabaseFileStorage(
            settings.supabase_url,
            settings.supabase_service_role_key.get_secret_value(),
            settings.storage_bucket,
            client,
        )
    return LocalFileStorage(settings.storage_local_path)
