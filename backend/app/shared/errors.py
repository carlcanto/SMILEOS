"""Formato único de error: ``{"error": {"code", "message", "request_id"}}``."""

import logging
import traceback
import uuid

import asyncpg  # type: ignore[import-untyped]
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.shared.domain import DomainError
from app.shared.validation_messages import spanish_message

logger = logging.getLogger("app.errors")

# Texto que Postgres no puede guardar (el carácter nulo \u0000, por ejemplo): es un error
# de quien envía los datos, no del servidor.
_BAD_TEXT_SQLSTATES = frozenset({"22021", "22P05"})


def _sqlstate(error: DBAPIError) -> str | None:
    state = getattr(error.orig, "sqlstate", None) or getattr(error.orig, "pgcode", None)
    return str(state) if state else None


# Clase 08 (conexión) y 57P (el servidor se apaga o todavía arranca): la base no está
# disponible, no es un error del programa.
_UNAVAILABLE_SQLSTATE_PREFIXES = ("08", "57P")
DATABASE_RETRY_AFTER_SECONDS = 5


def _raised_by_database_driver(error: BaseException) -> bool:
    """Un error de red (conexión rechazada, tiempo agotado) cuenta como "base caída" solo si
    salió del driver de Postgres o de SQLAlchemy; el mismo error al guardar un archivo no."""
    return any(
        str(frame.f_globals.get("__name__", "")).startswith(("asyncpg", "sqlalchemy"))
        for frame, _ in traceback.walk_tb(error.__traceback__)
    )


def is_database_unavailable(error: BaseException) -> bool:
    if isinstance(error, PoolTimeoutError):
        return True
    if isinstance(error, DBAPIError):
        state = _sqlstate(error) or ""
        return error.connection_invalidated or state.startswith(_UNAVAILABLE_SQLSTATE_PREFIXES)
    state = str(getattr(error, "sqlstate", "") or "")
    if isinstance(error, OSError) or state.startswith(_UNAVAILABLE_SQLSTATE_PREFIXES):
        return _raised_by_database_driver(error)
    return False


PAYLOAD_TOO_LARGE_MESSAGE = "La petición es demasiado grande."
# Los errores HTTP de Starlette traen su texto en inglés ("Not Found"); la web muestra
# ``error.message``, así que los más comunes se dan en español.
HTTP_MESSAGES = {
    404: "La dirección pedida no existe.",
    405: "Esa operación no está disponible en esta dirección.",
    413: PAYLOAD_TOO_LARGE_MESSAGE,
}

# Estado HTTP de cada código de error de negocio; un código desconocido es un 400.
STATUS_BY_CODE: dict[str, int] = {
    "not_authenticated": 401,
    "invalid_token": 401,
    "invalid_credentials": 401,
    "too_many_attempts": 429,
    "forbidden": 403,
    "user_not_found": 404,
    "email_already_exists": 409,
    "last_admin": 409,
    "self_deactivation": 409,
    "self_password_reset": 409,
    "weak_password": 422,
    "gender_required": 422,
    "wrong_current_password": 422,
    "patient_not_found": 404,
    "cedula_already_exists": 409,
    "invalid_birth_date": 422,
    "invalid_consent_date": 422,
    "required_field": 422,
    "validation_error": 422,
    "appointment_not_found": 404,
    "room_not_found": 404,
    "dentist_not_found": 404,
    "dentist_busy": 409,
    "room_busy": 409,
    "patient_busy": 409,
    "already_rescheduled": 409,
    "room_name_exists": 409,
    "appointment_closed": 409,
    "invalid_transition": 409,
    "appointment_not_started": 409,
    "concurrent_conflict": 409,
    "procedure_not_found": 404,
    "plan_not_found": 404,
    "plan_item_not_found": 404,
    "evolution_not_found": 404,
    "document_not_found": 404,
    "chart_not_found": 404,
    "procedure_code_exists": 409,
    "evolution_already_recorded": 409,
    "plan_item_locked": 409,
    "document_already_voided": 409,
    "invalid_teeth": 422,
    "appointment_patient_mismatch": 422,
    "image_not_found": 404,
    "stored_file_missing": 404,
    "empty_file": 422,
    "unsupported_file_type": 415,
    "file_too_large": 413,
    "storage_unavailable": 503,
    "payment_not_found": 404,
    "cash_closure_not_found": 404,
    "idempotency_key_reused": 422,
    "payment_already_voided": 409,
    "payment_closed": 409,
    "nothing_to_close": 409,
    "plan_item_patient_mismatch": 422,
    "alert_not_found": 404,
    "notification_not_found": 404,
    "notification_not_retryable": 409,
    "email_not_configured": 409,
    "invalid_period": 422,
    "invalid_cursor": 422,
    "inventory_item_not_found": 404,
    "inventory_item_archived": 409,
    "sku_taken": 409,
    "insufficient_stock": 409,
    "invalid_movement": 422,
    "invalid_reasons": 422,
    "invalid_schedule": 422,
    "invalid_status": 422,
    "appointment_in_past": 422,
}


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", None) or uuid.uuid4().hex


def error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: list[dict[str, object]] | None = None,
) -> JSONResponse:
    error: dict[str, object] = {
        "code": code,
        "message": message,
        "request_id": _request_id(request),
    }
    if details is not None:
        error["details"] = details
    return JSONResponse(status_code=status_code, content={"error": error})


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = "payload_too_large" if exc.status_code == 413 else f"http_{exc.status_code}"
        message = HTTP_MESSAGES.get(exc.status_code, str(exc.detail))
        return error_response(request, exc.status_code, code, message)

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError) -> JSONResponse:
        status_code = STATUS_BY_CODE.get(exc.code, 400)
        response = error_response(request, status_code, exc.code, exc.message)
        if status_code == 401:
            response.headers["WWW-Authenticate"] = "Bearer"
        if exc.retry_after is not None:
            response.headers["Retry-After"] = str(exc.retry_after)
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Se devuelve dónde y qué falló, nunca el valor recibido (puede ser un dato clínico).
        details = [
            {
                "loc": [str(part) for part in err["loc"]],
                "type": err["type"],
                "msg": spanish_message(err),
            }
            for err in exc.errors()
        ]
        return error_response(
            request, 422, "validation_error", "Los datos enviados no son válidos.", details
        )

    def database_unavailable(request: Request, exc: Exception) -> JSONResponse:
        # Sin traza: el aviso basta para saber qué pasó y no llena el log mientras dure.
        logger.warning(
            "database_unavailable",
            extra={"path": request.url.path, "error_type": type(exc).__name__},
        )
        response = error_response(
            request,
            503,
            "database_unavailable",
            "La base de datos no responde. Intente de nuevo en unos segundos.",
        )
        response.headers["Retry-After"] = str(DATABASE_RETRY_AFTER_SECONDS)
        return response

    @app.exception_handler(DBAPIError)
    async def database_error(request: Request, exc: DBAPIError) -> JSONResponse:
        if _sqlstate(exc) in _BAD_TEXT_SQLSTATES:
            return error_response(
                request,
                422,
                "invalid_characters",
                "El texto enviado tiene caracteres no permitidos.",
            )
        if is_database_unavailable(exc):
            return database_unavailable(request, exc)
        logger.error("unhandled_error", exc_info=exc, extra={"path": request.url.path})
        return error_response(request, 500, "internal_error", "Error interno del servidor.")

    # Errores que el driver lanza sin envolver al conectarse (conexión rechazada, tiempo
    # agotado, "la base está arrancando"). Con un manejador propio la respuesta sale aquí y
    # uvicorn no vuelve a registrar la traza; lo que no sea de la base sigue siendo un 500.
    async def driver_error(request: Request, exc: Exception) -> JSONResponse:
        if is_database_unavailable(exc):
            return database_unavailable(request, exc)
        logger.error("unhandled_error", exc_info=exc, extra={"path": request.url.path})
        return error_response(request, 500, "internal_error", "Error interno del servidor.")

    for error_type in (OSError, PoolTimeoutError, asyncpg.PostgresError):
        app.add_exception_handler(error_type, driver_error)

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        if is_database_unavailable(exc):
            return database_unavailable(request, exc)
        logger.exception("unhandled_error", extra={"path": request.url.path})
        return error_response(request, 500, "internal_error", "Error interno del servidor.")
