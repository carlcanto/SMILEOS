import ast
from pathlib import Path

from app.shared.fields import FIELD_LABELS, required_field

APP = Path(__file__).resolve().parents[1] / "app"


def _strings(node: ast.AST | None) -> set[str]:
    if isinstance(node, ast.Tuple):
        return {
            e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)
        }
    return set()


def required_names_in_code() -> set[str]:
    """Nombres de campos que pueden llegar a ``required_field(name)``.

    Toma las tuplas que recorren los ``for name in ...`` que llaman a ``required_field`` (escritas
    ahí o en una constante del módulo) y las que se pasan a ``_no_nulls``.
    """
    names: set[str] = set()
    for path in APP.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        if "required_field(name)" not in source:
            continue
        tree = ast.parse(source)
        constants = {
            target.id: node.value
            for node in tree.body
            if isinstance(node, ast.Assign)
            for target in node.targets
            if isinstance(target, ast.Name)
        }
        for node in ast.walk(tree):
            if isinstance(node, ast.For) and "required_field" in ast.unparse(node):
                iterable = node.iter
                if isinstance(iterable, ast.Name):
                    names |= _strings(constants.get(iterable.id))
                names |= _strings(iterable)
            if isinstance(node, ast.Call) and ast.unparse(node.func) == "_no_nulls":
                names |= _strings(node.args[1] if len(node.args) > 1 else None)
    return names


def test_cada_campo_obligatorio_tiene_nombre_en_espanol() -> None:
    names = required_names_in_code()
    assert {"first_name", "dentist_id", "sku", "estimated_cost", "kind"} <= names
    missing = sorted(name for name in names if name.isidentifier() and name not in FIELD_LABELS)
    assert missing == []


def test_el_mensaje_usa_el_nombre_en_espanol() -> None:
    error = required_field("unit_cost")
    assert error.code == "required_field"
    assert error.message == "El campo «costo unitario» no puede quedar vacío."
