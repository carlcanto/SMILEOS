"""docs/variables-de-entorno.md describe todas las variables de Settings, tal como son."""

import re
from pathlib import Path

from pydantic.fields import FieldInfo
from pydantic_core import PydanticUndefined

from app.shared.config import Settings

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "variables-de-entorno.md"
COMPOSE = ROOT / "deploy" / "docker-compose.local.yml"
CLOUD_EXAMPLE = ROOT / "deploy" / "env" / ".env.cloud.example"
ROW = re.compile(r"^\| `([A-Z_]+)` \| ([^|]+) \| [^|]+ \| ([^|]+) \| ([^|]+) \|$", re.M)


def _default(field: FieldInfo) -> str:
    value = field.default
    if value is PydanticUndefined:
        return "obligatoria"
    if value is None or value == []:
        return "(vacío)"
    if isinstance(value, bool):
        return "`true`" if value else "`false`"
    if isinstance(value, float) and value.is_integer():
        return f"`{int(value)}`"
    return f"`{value}`"


def _local(name: str, compose: str) -> str:
    match = re.search(rf"^  {name}: (.*)$", compose, re.M)
    if match is None:
        return "no se pasa"
    return "deploy/.env" if "${" in match.group(1) else "fija"


def _cloud(name: str, example: str) -> str:
    return "sí" if re.search(rf"^#? *{name}=", example, re.M) else "no"


def _documented() -> dict[str, tuple[str, str, str]]:
    rows = ROW.findall(DOC.read_text(encoding="utf-8"))
    return {
        name: (default.strip(), local.strip(), cloud.strip())
        for name, default, local, cloud in rows
    }


def test_cada_variable_esta_documentada_una_vez() -> None:
    rows = ROW.findall(DOC.read_text(encoding="utf-8"))
    names = [row[0] for row in rows]
    expected = {name.upper() for name in Settings.model_fields}
    assert len(names) == len(set(names)), "una variable aparece dos veces"
    assert set(names) - expected == set(), "variables documentadas que ya no existen"
    assert expected - set(names) == set(), "variables sin documentar"


def test_valores_y_columnas_coinciden_con_el_codigo() -> None:
    documented = _documented()
    compose = COMPOSE.read_text(encoding="utf-8")
    example = CLOUD_EXAMPLE.read_text(encoding="utf-8")
    for field_name, field in Settings.model_fields.items():
        name = field_name.upper()
        expected = (_default(field), _local(name, compose), _cloud(name, example))
        assert documented[name] == expected, name
