"""Ajustes a la documentación de la API (``/docs`` y ``/openapi.json``).

FastAPI documenta los errores de validación con su formato propio (``{"detail": [...]}``),
pero SmileOS responde todos los errores con ``{"error": {...}}`` (``app.shared.errors``).
Aquí se corrige la documentación para que diga lo que la API devuelve de verdad.
"""

from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi

ERROR_SCHEMA: dict[str, Any] = {
    "title": "ErrorResponse",
    "type": "object",
    "required": ["error"],
    "properties": {
        "error": {
            "type": "object",
            "required": ["code", "message", "request_id"],
            "properties": {
                "code": {"type": "string", "description": "Código estable, en inglés."},
                "message": {"type": "string", "description": "Mensaje en español."},
                "request_id": {"type": "string"},
                "details": {
                    "type": "array",
                    "description": "Solo en `validation_error`: dónde y qué falló.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "loc": {"type": "array", "items": {"type": "string"}},
                            "type": {"type": "string"},
                            "msg": {"type": "string"},
                        },
                    },
                },
            },
        }
    },
}

_ERROR_REF = {"$ref": "#/components/schemas/ErrorResponse"}


def _error(description: str) -> dict[str, Any]:
    return {"description": description, "content": {"application/json": {"schema": _ERROR_REF}}}


def build_openapi(app: FastAPI) -> dict[str, Any]:
    schema = get_openapi(
        title=app.title,
        version=app.version,
        openapi_version=app.openapi_version,
        summary=app.summary,
        description=app.description,
        routes=app.routes,
        tags=app.openapi_tags,
        servers=app.servers,
    )
    for operations in schema.get("paths", {}).values():
        for operation in operations.values():
            responses = operation.setdefault("responses", {})
            for response in responses.values():
                if response.get("description") == "Successful Response":
                    response["description"] = "Respuesta correcta"
            if "422" in responses:
                responses["422"] = _error("Los datos enviados no son válidos.")
            if operation.get("security"):
                responses.setdefault("401", _error("Falta la sesión o ya venció."))
    components = schema.setdefault("components", {}).setdefault("schemas", {})
    components.pop("HTTPValidationError", None)
    components.pop("ValidationError", None)
    components["ErrorResponse"] = ERROR_SCHEMA
    return schema


def install_openapi(app: FastAPI) -> None:
    def openapi() -> dict[str, Any]:
        if app.openapi_schema is None:
            app.openapi_schema = build_openapi(app)
        return app.openapi_schema

    app.openapi = openapi  # type: ignore[method-assign]
