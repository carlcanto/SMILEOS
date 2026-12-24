"""Piezas comunes de la capa de dominio y aplicación (sin FastAPI ni SQL)."""

from dataclasses import dataclass


class DomainError(Exception):
    """Error de negocio con un código estable.

    La capa ``api`` lo traduce a una respuesta HTTP con ``STATUS_BY_CODE``; el dominio
    y los casos de uso no conocen HTTP.
    """

    def __init__(self, code: str, message: str, *, retry_after: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        # Segundos que el cliente debe esperar antes de reintentar (cabecera Retry-After).
        self.retry_after = retry_after


@dataclass(frozen=True)
class RequestContext:
    """Datos de la petición que se guardan en la auditoría."""

    ip: str | None = None
    request_id: str | None = None


class RetryableConflict(Exception):
    """Dos transacciones se bloquearon entre sí y la base abortó una (por ejemplo, dos
    citas simultáneas en el mismo horario). Repetir el caso de uso da el resultado real:
    la otra transacción ya terminó."""


# Lo que la base reporta como choque entre transacciones: bloqueo mutuo y fallo de
# serialización. Ambos se resuelven repitiendo la transacción.
RETRYABLE_SQLSTATES = frozenset({"40P01", "40001"})
