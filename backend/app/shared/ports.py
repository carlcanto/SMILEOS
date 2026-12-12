"""Puertos comunes: lo que el negocio necesita del exterior y no quiere conocer."""

from datetime import datetime
from typing import Protocol


class Clock(Protocol):
    def now(self) -> datetime:
        """Instante actual, siempre con zona horaria UTC."""
        ...


class UnitOfWork(Protocol):
    """Quien ejecuta el caso de uso decide cuándo confirmar la transacción."""

    async def commit(self) -> None: ...


class FileStorage(Protocol):
    """Dónde se guardan los archivos (disco local o Supabase Storage). El negocio solo
    conoce la clave; el adaptador decide la ubicación real."""

    async def save(self, key: str, content: bytes, content_type: str) -> None:
        """Guarda un archivo nuevo. Lanza ``StorageError`` si ya existe o si falla."""
        ...

    async def read(self, key: str) -> bytes:
        """Lanza ``StoredFileMissing`` si no existe y ``StorageError`` si falla."""
        ...

    async def delete(self, key: str) -> None:
        """Borra el archivo; no falla si ya no existe."""
        ...
