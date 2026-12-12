"""El catálogo ``docs/codigos-de-error.md`` nombra todos los códigos de error de la API."""

import re
from pathlib import Path

from app.shared.errors import STATUS_BY_CODE

CATALOG = Path(__file__).resolve().parents[2] / "docs" / "codigos-de-error.md"
# Los que arma el manejador de errores sin pasar por STATUS_BY_CODE.
HANDLER_CODES = {
    "payload_too_large",
    "invalid_characters",
    "internal_error",
    "database_unavailable",
}


def test_el_catalogo_de_errores_esta_completo() -> None:
    rows = re.findall(r"^\| `([a-z_]+)` \|", CATALOG.read_text(encoding="utf-8"), re.M)
    documented = set(rows) - {"code"}  # el encabezado de cada tabla
    assert sorted((set(STATUS_BY_CODE) | HANDLER_CODES) - documented) == []
    # Y no nombra códigos que ya no existen.
    assert sorted(documented - set(STATUS_BY_CODE) - HANDLER_CODES) == []
