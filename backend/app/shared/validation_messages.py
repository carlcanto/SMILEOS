"""Mensajes en español para los errores de validación de los datos recibidos.

Solo se usan los límites que define el esquema (largo mínimo, valores permitidos);
el valor que envió el cliente nunca entra en el mensaje.
"""

from collections.abc import Mapping
from typing import Any

_MESSAGES: dict[str, str] = {
    "missing": "Falta este campo.",
    "extra_forbidden": "Este campo no se acepta.",
    "json_invalid": "El cuerpo no es un JSON válido.",
    "model_attributes_type": "Se esperaba un objeto.",
    "dict_type": "Se esperaba un objeto.",
    "list_type": "Se esperaba una lista.",
    "string_type": "Se esperaba un texto.",
    "string_too_short": "Debe tener al menos {min_length} caracteres.",
    "string_too_long": "Debe tener como máximo {max_length} caracteres.",
    "string_pattern_mismatch": "No tiene el formato esperado.",
    "too_short": "Debe tener al menos {min_length} elementos.",
    "too_long": "Debe tener como máximo {max_length} elementos.",
    "int_type": "Se esperaba un número entero.",
    "int_parsing": "Se esperaba un número entero.",
    "int_from_float": "Se esperaba un número entero.",
    "float_type": "Se esperaba un número.",
    "float_parsing": "Se esperaba un número.",
    "decimal_type": "Se esperaba un número.",
    "decimal_parsing": "Se esperaba un número.",
    "decimal_max_digits": "Tiene más dígitos de los permitidos.",
    "decimal_max_places": "Tiene más decimales de los permitidos.",
    "bool_type": "Se esperaba verdadero o falso.",
    "bool_parsing": "Se esperaba verdadero o falso.",
    "date_type": "Se esperaba una fecha (AAAA-MM-DD).",
    "date_parsing": "Se esperaba una fecha (AAAA-MM-DD).",
    "date_from_datetime_parsing": "Se esperaba una fecha (AAAA-MM-DD).",
    "date_from_datetime_inexact": "Se esperaba una fecha sin hora.",
    "datetime_type": "Se esperaba una fecha y hora.",
    "datetime_parsing": "Se esperaba una fecha y hora.",
    "datetime_from_date_parsing": "Se esperaba una fecha y hora.",
    "timezone_aware": "La fecha y hora debe incluir la zona horaria.",
    "time_type": "Se esperaba una hora (HH:MM).",
    "time_parsing": "Se esperaba una hora (HH:MM).",
    "uuid_type": "Se esperaba un identificador válido.",
    "uuid_parsing": "Se esperaba un identificador válido.",
    "greater_than": "Debe ser mayor que {gt}.",
    "greater_than_equal": "Debe ser mayor o igual que {ge}.",
    "less_than": "Debe ser menor que {lt}.",
    "less_than_equal": "Debe ser menor o igual que {le}.",
    "enum": "Valor no permitido. Valores aceptados: {expected}.",
    "literal_error": "Valor no permitido. Valores aceptados: {expected}.",
    "value_error": "{reason}",
    "assertion_error": "{reason}",
}

# Cuando el mínimo es 1 el mensaje general queda raro ("al menos 1 caracteres").
_SINGULAR = {
    "string_too_short": "No puede quedar vacío.",
    "too_short": "Debe tener al menos un elemento.",
}

# Prefijos que Pydantic antepone a los mensajes de los validadores propios.
_PREFIXES = ("Value error, ", "Assertion failed, ")
# Solo estas llaves del contexto se usan: son límites del esquema, no datos del cliente.
_SAFE_CONTEXT = ("min_length", "max_length", "gt", "ge", "lt", "le", "expected")


def spanish_message(error: Mapping[str, Any]) -> str:
    """Devuelve el mensaje en español para un error de validación de Pydantic."""
    original = str(error.get("msg", ""))
    template = _MESSAGES.get(str(error.get("type", "")))
    if template is None:
        return original
    reason = original
    for prefix in _PREFIXES:
        if reason.startswith(prefix):
            reason = reason[len(prefix) :]
            break
    context = error.get("ctx") or {}
    singular = _SINGULAR.get(str(error.get("type", "")))
    if singular is not None and context.get("min_length") == 1:
        return singular
    values = {key: _plain(context[key]) for key in _SAFE_CONTEXT if key in context}
    try:
        return template.format(reason=reason, **values)
    except (KeyError, IndexError, ValueError):
        return original


def _plain(value: Any) -> str:
    # Pydantic escribe los valores permitidos como "'a', 'b' or 'c'".
    return str(value).replace(" or ", " o ")
