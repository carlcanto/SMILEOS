from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

import pytest
from pydantic import BaseModel, Field, ValidationError, field_validator

from app.shared.validation_messages import spanish_message


class Color(StrEnum):
    ROJO = "rojo"
    AZUL = "azul"


class Ficha(BaseModel):
    nombre: str = Field(min_length=2, max_length=5)
    edad: int = Field(ge=0, le=120)
    dientes: list[int] = Field(min_length=1)
    id: UUID
    color: Color
    fase: Literal["inicial", "final"]
    nota: str

    @field_validator("nota")
    @classmethod
    def sin_x(cls, value: str) -> str:
        if "x" in value:
            raise ValueError("La nota no admite x.")
        return value


def _errors(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    with pytest.raises(ValidationError) as info:
        Ficha.model_validate(data)
    return {str(err["loc"][0]): dict(err) for err in info.value.errors()}


def test_los_errores_comunes_se_explican_en_espanol() -> None:
    errors = _errors(
        {
            "nombre": "dato-clinico-largo",
            "edad": 500,
            "dientes": [],
            "id": "no-es-uuid",
            "color": "verde",
            "fase": "media",
            "nota": "texto x",
        }
    )
    messages = {field: spanish_message(err) for field, err in errors.items()}
    assert messages == {
        "nombre": "Debe tener como máximo 5 caracteres.",
        "edad": "Debe ser menor o igual que 120.",
        "dientes": "Debe tener al menos un elemento.",
        "id": "Se esperaba un identificador válido.",
        "color": "Valor no permitido. Valores aceptados: 'rojo' o 'azul'.",
        "fase": "Valor no permitido. Valores aceptados: 'inicial' o 'final'.",
        "nota": "La nota no admite x.",
    }
    assert not any("dato-clinico" in message for message in messages.values())


def test_campo_faltante_y_tipo_desconocido() -> None:
    errors = _errors({})
    assert spanish_message(errors["nombre"]) == "Falta este campo."
    raro = {"type": "un_tipo_nuevo", "msg": "Original"}
    assert spanish_message(raro) == "Original"
