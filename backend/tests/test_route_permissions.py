"""Ningún endpoint queda abierto por olvido y el rol ``soporte`` no ve datos de la clínica.

Recorre todas las rutas del esquema OpenAPI, así una ruta nueva entra sola en la revisión.
"""

import os
import re
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi.testclient import TestClient

from app.modules.identity.domain.entities import Role
from tests.conftest import UserFactory, bearer, login, requires_database

# Rutas que se usan sin sesión.
PUBLIC = {
    ("post", "/api/v1/auth/login"),
    ("post", "/api/v1/auth/refresh"),
    # Nombre de la clínica y opciones de la web: nada privado.
    ("get", "/api/v1/config/public"),
}
# Lo que cualquier persona con sesión puede hacer, también soporte.
ANY_SESSION = {
    ("get", "/api/v1/auth/me"),
    ("post", "/api/v1/auth/logout"),
    ("post", "/api/v1/auth/change-password"),
    ("get", "/api/v1/directory/dentists"),
}


def api_operations(client: TestClient) -> list[tuple[str, str]]:
    schema: dict[str, Any] = client.get("/openapi.json").json()
    return [
        (method, path)
        for path, operations in schema["paths"].items()
        if path.startswith("/api/v1/")
        for method in operations
    ]


def call(client: TestClient, method: str, path: str, headers: dict[str, str]) -> Any:
    url = re.sub(r"\{[^}]+\}", str(uuid4()), path)
    return client.request(method, url, headers=headers, json={})


@requires_database
def test_sin_sesion_solo_responden_login_y_refresco(client: TestClient) -> None:
    operations = api_operations(client)
    assert len(operations) > 80
    open_routes = []
    for method, path in operations:
        if (method, path) in PUBLIC:
            continue
        response = call(client, method, path, {})
        if response.status_code != 401:
            open_routes.append((method, path, response.status_code))
    assert open_routes == []


@requires_database
def test_soporte_no_entra_a_datos_de_la_clinica(client: TestClient, make_user: UserFactory) -> None:
    make_user(email="soporte@clinica.test", roles=(Role.SOPORTE,))
    headers = bearer(login(client, "soporte@clinica.test"))
    allowed = []
    for method, path in api_operations(client):
        if (method, path) in PUBLIC | ANY_SESSION or path.endswith("/auth/logout"):
            continue
        response = call(client, method, path, headers)
        if response.status_code != 403:
            allowed.append((method, path, response.status_code))
    assert allowed == []


MATRIX_FILE = Path(__file__).resolve().parents[2] / "docs" / "seguridad" / "matriz-de-permisos.md"
MATRIX_ROLES = (Role.ADMIN, Role.ODONTOLOGO, Role.RECEPCION, Role.SOPORTE)
MATRIX_HEADER = """# Matriz de permisos de la API

Quién puede usar cada operación de `/api/v1`. "sí" quiere decir que el rol pasa el control
de acceso (la operación puede responder después 404 o 422 según los datos); "no", que
responde 403. Sin sesión, todo responde 401 salvo `POST /auth/login`, `POST /auth/refresh`
y `GET /config/public`. `POST /auth/logout` lo usa cualquier sesión.

Este archivo lo comprueba `backend/tests/test_route_permissions.py`: si una ruta o un
permiso cambia, la prueba falla. Para regenerarlo, correr la prueba con
`UPDATE_PERMISSION_MATRIX=1`.

| Operación | admin | odontólogo | recepción | soporte |
| --- | --- | --- | --- | --- |
"""


@requires_database
def test_la_matriz_de_permisos_documentada_coincide_con_la_api(
    client: TestClient, make_user: UserFactory
) -> None:
    headers = {}
    for role in MATRIX_ROLES:
        email = f"{role.value}@matriz.test"
        make_user(email=email, roles=(role,))
        headers[role] = bearer(login(client, email))
    rows = []
    for method, path in sorted(api_operations(client), key=lambda op: (op[1], op[0])):
        if (method, path) in PUBLIC or path.endswith("/auth/logout"):
            continue
        cells = [
            "no" if call(client, method, path, headers[role]).status_code == 403 else "sí"
            for role in MATRIX_ROLES
        ]
        rows.append(f"| `{method.upper()} {path.removeprefix('/api/v1')}` | {' | '.join(cells)} |")
    expected = MATRIX_HEADER + "\n".join(rows) + "\n"
    if os.environ.get("UPDATE_PERMISSION_MATRIX") == "1":
        MATRIX_FILE.write_text(expected)
    assert MATRIX_FILE.read_text() == expected, (
        "La matriz de permisos cambió: revisar el cambio y regenerar el archivo con "
        "UPDATE_PERMISSION_MATRIX=1"
    )
