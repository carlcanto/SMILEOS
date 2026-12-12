"""Ningún endpoint queda abierto por olvido y el rol ``soporte`` no ve datos de la clínica.

Recorre todas las rutas del esquema OpenAPI, así una ruta nueva entra sola en la revisión.
"""

import re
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
