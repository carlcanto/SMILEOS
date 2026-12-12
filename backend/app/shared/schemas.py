"""Esquemas de la API compartidos por todos los módulos."""

from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, StringConstraints


class Page[T](BaseModel):
    items: list[T]
    total: int
    page: int
    per_page: int


def blank_to_none(value: Any) -> Any:
    """El frontend envía "" en los campos vacíos: se guardan como ``None``."""
    if isinstance(value, str) and not value.strip():
        return None
    return value


# Texto opcional: se recortan espacios y "" se guarda como None.
OptText60 = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] | None,
    BeforeValidator(blank_to_none),
]
OptText120 = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None,
    BeforeValidator(blank_to_none),
]
OptText200 = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None,
    BeforeValidator(blank_to_none),
]
OptText500 = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None,
    BeforeValidator(blank_to_none),
]
OptText2000 = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None,
    BeforeValidator(blank_to_none),
]
# Texto obligatorio, no vacío.
Name60 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Reason500 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
