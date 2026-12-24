"""Las capas del monolito modular (ADR-0001): el dominio y los casos de uso no dependen de
la base de datos, del framework web ni de la infraestructura de otro módulo."""

import ast
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
FRAMEWORKS = ("sqlalchemy", "fastapi", "starlette", "asyncpg", "pydantic", "httpx", "alembic")
OUTER_LAYERS = ("infrastructure", "api", "composition")


def _imports(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module)
    return names


def _inner_files(layer: str) -> list[Path]:
    return sorted(APP.glob(f"modules/*/{layer}/**/*.py")) + sorted(
        APP.glob(f"modules/*/{layer}.py")
    )


def _shared_closure(names: set[str]) -> set[Path]:
    """Módulos de ``app.shared`` que se cargan, directa o indirectamente, desde ``names``."""
    pending = [n for n in names if n.startswith("app.shared.")]
    seen: set[Path] = set()
    while pending:
        path = APP / Path(*pending.pop().split(".")[1:]).with_suffix(".py")
        if path in seen or not path.exists():
            continue
        seen.add(path)
        pending.extend(n for n in _imports(path) if n.startswith("app.shared."))
    return seen


def _violations(files: list[Path], forbidden_modules: tuple[str, ...] = ()) -> list[str]:
    problems: list[str] = []
    for path in files:
        names = _imports(path)
        for name in names:
            parts = name.split(".")
            if parts[0] in FRAMEWORKS:
                problems.append(f"{path.relative_to(APP)} importa {name}")
            if name.startswith("app.modules.") and len(parts) > 3 and parts[3] in OUTER_LAYERS:
                problems.append(f"{path.relative_to(APP)} importa {name}")
            if name.startswith("app.modules.") and len(parts) > 3 and parts[3] in forbidden_modules:
                problems.append(f"{path.relative_to(APP)} importa {name}")
            if name in ("app.main", "app.worker"):
                problems.append(f"{path.relative_to(APP)} importa {name}")
        for shared in _shared_closure(names):
            problems.extend(
                f"{path.relative_to(APP)} carga {shared.relative_to(APP)}, que importa {n}"
                for n in _imports(shared)
                if n.split(".")[0] in FRAMEWORKS
            )
    return sorted(set(problems))


def test_el_dominio_no_depende_de_frameworks_ni_de_otras_capas() -> None:
    files = _inner_files("domain")
    assert len(files) >= 10
    assert _violations(files, forbidden_modules=("application",)) == []


def test_los_casos_de_uso_no_dependen_de_frameworks_ni_de_infraestructura() -> None:
    files = _inner_files("application")
    assert len(files) >= 10
    assert _violations(files) == []
