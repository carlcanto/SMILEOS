"""Formato único de error: ``{"error": {"code", "message", "request_id"}}``."""

import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.shared.domain import DomainError

logger = logging.getLogger("app.errors")

# Texto que Postgres no puede guardar (el carácter nulo \u0000, por ejemplo): es un error
# de quien envía los datos, no del servidor.
_BAD_TEXT_SQLSTATES = frozenset({"22021", "22P05"})


def _sqlstate(error: DBAPIError) -> str | None:
    state = getattr(error.orig, "sqlstate", None) or getattr(error.orig, "pgcode", None)
    return str(state) if state else None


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
        return error_response(request, exc.status_code, f"http_{exc.status_code}", str(exc.detail))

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
            {"loc": [str(part) for part in err["loc"]], "type": err["type"], "msg": err["msg"]}
            for err in exc.errors()
        ]
        return error_response(
            request, 422, "validation_error", "Los datos enviados no son válidos.", details
        )

    @app.exception_handler(DBAPIError)
    async def database_error(request: Request, exc: DBAPIError) -> JSONResponse:
        if _sqlstate(exc) in _BAD_TEXT_SQLSTATES:
            return error_response(
                request,
                422,
                "invalid_characters",
                "El texto enviado tiene caracteres no permitidos.",
            )
        logger.error("unhandled_error", exc_info=exc, extra={"path": request.url.path})
        return error_response(request, 500, "internal_error", "Error interno del servidor.")

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled_error", extra={"path": request.url.path})
        return error_response(request, 500, "internal_error", "Error interno del servidor.")
