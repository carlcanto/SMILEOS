"""El catálogo ``docs/bitacora-acciones.md`` nombra todo lo que el código guarda en la bitácora.

Revisa el código: cada texto en ``snake_case`` que se pasa a una llamada de auditoría (acción,
``entity_type`` o ``resource``) debe aparecer entre comillas invertidas en el catálogo.
"""

import ast
import re
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
CATALOG = BACKEND.parent / "docs" / "bitacora-acciones.md"
SNAKE = re.compile(r"[a-z]+(_[a-z]+)+")


def _is_audit_call(node: ast.Call) -> bool:
    name = ast.unparse(node.func).rsplit(".", 1)[-1]
    return name.endswith(("audit", "_event")) or name == "AuditEvent"


def recorded_names() -> set[str]:
    names: set[str] = set()
    for path in (BACKEND / "app").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and _is_audit_call(node)):
                continue
            values = [*node.args[:3], *(k.value for k in node.keywords if k.arg == "action")]
            for value in values:
                for inner in ast.walk(value):
                    if (
                        isinstance(inner, ast.Constant)
                        and isinstance(inner.value, str)
                        and SNAKE.fullmatch(inner.value)
                    ):
                        names.add(inner.value)
    return names


def test_el_catalogo_de_la_bitacora_esta_completo() -> None:
    documented = set(re.findall(r"`([a-z_]+)`", CATALOG.read_text(encoding="utf-8")))
    names = recorded_names()
    assert len(names) > 40
    assert sorted(names - documented) == []
