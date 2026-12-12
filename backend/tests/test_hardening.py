"""S9: límite de intentos de login, IP real tras el proxy, cabeceras y cambio de contraseña
por un administrador."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.modules.identity.domain.entities import Role
from app.shared.config import Settings
from tests.conftest import (
    DEFAULT_PASSWORD,
    UserFactory,
    bearer,
    login,
    requires_database,
    run_sql,
)

WRONG = "otra-contrasena-1"
NEW_PASSWORD = "contrasena-nueva-segura-9"


def attempt(
    client: TestClient,
    email: str = "admin@example.com",
    password: str = WRONG,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], dict[str, object]]:
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}, headers=headers
    )
    return response.status_code, dict(response.headers), response.json()


def actions(action: str) -> list[tuple[object, ...]]:
    return run_sql(
        "SELECT details, ip, entity_type FROM audit_log WHERE action = CAST(:a AS varchar)"
        " ORDER BY occurred_at, id",
        a=action,
    )


@pytest.fixture
def strict_client(settings: Settings, clean_database: None) -> Iterator[TestClient]:
    configured = settings.model_copy(
        update={
            "login_max_failures": 3,
            "login_ip_max_failures": 8,
            "login_lockout_minutes": 10,
            # El límite por IP se activa con proxies de confianza; TestClient llega como
            # "testclient".
            "trusted_proxies": ["testclient"],
        }
    )
    with TestClient(create_app(configured)) as test_client:
        yield test_client


# --- límite de intentos ---------------------------------------------------------------------


@requires_database
def test_la_cuenta_se_bloquea_tras_los_fallos_y_ni_la_contrasena_correcta_entra(
    strict_client: TestClient, make_user: UserFactory
) -> None:
    make_user()
    for _ in range(3):
        status, _, body = attempt(strict_client)
        assert status == 401
    status, headers, body = attempt(strict_client, password=DEFAULT_PASSWORD)
    assert status == 429
    assert body["error"]["code"] == "too_many_attempts"  # type: ignore[index]
    assert 9 * 60 < int(headers["retry-after"]) <= 10 * 60
    assert "10 minutos" in body["error"]["message"]  # type: ignore[index]

    locked = actions("login_locked")
    assert len(locked) == 1
    assert locked[0][0] == {"scope": "account", "minutes": 10}
    reasons = [row[0]["reason"] for row in actions("login_failed")]  # type: ignore[index]
    assert reasons == ["bad_password"] * 3 + ["blocked"]


@requires_database
def test_un_correo_inexistente_se_bloquea_igual_y_no_se_distingue(
    strict_client: TestClient, make_user: UserFactory
) -> None:
    make_user()
    results = []
    for email in ("admin@example.com", "nadie@example.com"):
        for _ in range(3):
            attempt(strict_client, email=email)
        status, headers, body = attempt(strict_client, email=email)
        results.append((status, body["error"]["code"], "retry-after" in headers))  # type: ignore[index]
    assert results[0] == results[1] == (429, "too_many_attempts", True)


@requires_database
def test_la_tabla_no_guarda_correos_ni_ips(
    strict_client: TestClient, make_user: UserFactory
) -> None:
    make_user()
    attempt(strict_client, headers={"X-Forwarded-For": "203.0.113.9"})
    rows = run_sql("SELECT key_hash, failures FROM login_throttle")
    assert len(rows) == 2  # cuenta e IP
    for key_hash, failures in rows:
        assert len(key_hash) == 64 and "@" not in key_hash and "." not in key_hash
        assert failures == 1


@requires_database
def test_un_login_correcto_reinicia_el_contador_de_la_cuenta(
    strict_client: TestClient, make_user: UserFactory
) -> None:
    make_user()
    for _ in range(2):
        attempt(strict_client)
    login(strict_client)
    for _ in range(2):
        assert attempt(strict_client)[0] == 401
    assert attempt(strict_client, password=DEFAULT_PASSWORD)[0] == 200


@requires_database
def test_el_bloqueo_vence_y_la_ventana_reinicia_el_conteo(
    strict_client: TestClient, make_user: UserFactory
) -> None:
    make_user()
    for _ in range(3):
        attempt(strict_client)
    assert attempt(strict_client, password=DEFAULT_PASSWORD)[0] == 429
    run_sql("UPDATE login_throttle SET locked_until = now() - interval '1 second'")
    login(strict_client)

    # Dos fallos viejos (fuera de la ventana de 15 minutos) no suman con los nuevos.
    for _ in range(2):
        attempt(strict_client)
    run_sql("UPDATE login_throttle SET window_started_at = now() - interval '16 minutes'")
    for _ in range(2):
        assert attempt(strict_client)[0] == 401
    login(strict_client)


@requires_database
def test_una_ip_que_prueba_muchas_cuentas_se_bloquea(
    strict_client: TestClient, make_user: UserFactory
) -> None:
    make_user()
    for number in range(8):
        assert attempt(strict_client, email=f"persona{number}@example.com")[0] == 401
    # Otra cuenta, con su contraseña correcta, desde la misma IP: bloqueada.
    status, _, _ = attempt(strict_client, password=DEFAULT_PASSWORD)
    assert status == 429
    scopes = [row[0]["scope"] for row in actions("login_locked")]  # type: ignore[index]
    assert scopes == ["ip"]


@requires_database
def test_sin_proxies_de_confianza_no_hay_limite_por_ip(
    settings: Settings, clean_database: None, make_user: UserFactory
) -> None:
    # Detrás de un proxy sin TRUSTED_PROXIES todos llegan con la misma IP: limitar por IP
    # bloquearía a toda la clínica. Solo cuenta el límite por cuenta.
    configured = settings.model_copy(
        update={"login_max_failures": 3, "login_ip_max_failures": 2, "trusted_proxies": []}
    )
    with TestClient(create_app(configured)) as client:
        make_user()
        for number in range(4):
            assert attempt(client, email=f"persona{number}@example.com")[0] == 401
        assert attempt(client, password=DEFAULT_PASSWORD)[0] == 200
    assert len(run_sql("SELECT key_hash FROM login_throttle")) == 4  # solo cuentas


@requires_database
def test_admin_desbloquea_una_cuenta(strict_client: TestClient, make_user: UserFactory) -> None:
    make_user()
    target = make_user(email="recepcion@example.com", roles=[Role.RECEPCION])
    admin_tokens = login(strict_client)
    for _ in range(3):
        attempt(strict_client, email="recepcion@example.com")
    assert (
        attempt(strict_client, email="recepcion@example.com", password=DEFAULT_PASSWORD)[0] == 429
    )

    response = strict_client.post(f"/api/v1/users/{target.id}/unlock", headers=bearer(admin_tokens))
    assert response.status_code == 204
    login(strict_client, email="recepcion@example.com")
    assert len(actions("login_unlocked")) == 1


# --- cambio de contraseña por el administrador ---------------------------------------------


@requires_database
def test_admin_fija_una_contrasena_nueva_y_cierra_las_sesiones(
    client: TestClient, make_user: UserFactory
) -> None:
    make_user()
    target = make_user(email="doctora@example.com", roles=[Role.ODONTOLOGO])
    admin_tokens = login(client)
    old_session = login(client, email="doctora@example.com")

    response = client.post(
        f"/api/v1/users/{target.id}/reset-password",
        json={"new_password": NEW_PASSWORD},
        headers=bearer(admin_tokens),
    )
    assert response.status_code == 204
    refreshed = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": old_session["refresh_token"]}
    )
    assert refreshed.status_code == 401
    assert attempt(client, email="doctora@example.com", password=DEFAULT_PASSWORD)[0] == 401
    login(client, email="doctora@example.com", password=NEW_PASSWORD)

    rows = actions("password_reset")
    assert len(rows) == 1
    assert NEW_PASSWORD not in str(run_sql("SELECT details FROM audit_log"))


@requires_database
def test_cambio_de_contrasena_por_admin_valida_y_protege(
    client: TestClient, make_user: UserFactory
) -> None:
    admin = make_user()
    target = make_user(email="recepcion@example.com", roles=[Role.RECEPCION])
    admin_tokens = login(client)
    staff_tokens = login(client, email="recepcion@example.com")

    weak = client.post(
        f"/api/v1/users/{target.id}/reset-password",
        json={"new_password": "recepcion@example.com"},
        headers=bearer(admin_tokens),
    )
    assert weak.status_code == 422
    assert "recepcion@example.com" not in weak.text

    own = client.post(
        f"/api/v1/users/{admin.id}/reset-password",
        json={"new_password": NEW_PASSWORD},
        headers=bearer(admin_tokens),
    )
    assert own.status_code == 409
    assert own.json()["error"]["code"] == "self_password_reset"

    forbidden = client.post(
        f"/api/v1/users/{admin.id}/reset-password",
        json={"new_password": NEW_PASSWORD},
        headers=bearer(staff_tokens),
    )
    assert forbidden.status_code == 403

    missing = client.post(
        "/api/v1/users/00000000-0000-0000-0000-000000000000/reset-password",
        json={"new_password": NEW_PASSWORD},
        headers=bearer(admin_tokens),
    )
    assert missing.status_code == 404
    unlock_missing = client.post(
        "/api/v1/users/00000000-0000-0000-0000-000000000000/unlock",
        headers=bearer(admin_tokens),
    )
    assert unlock_missing.status_code == 404


# --- IP real detrás del proxy ---------------------------------------------------------------


@requires_database
def test_sin_proxies_de_confianza_se_ignora_x_forwarded_for(
    client: TestClient, make_user: UserFactory
) -> None:
    make_user()
    login_response = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com", "password": DEFAULT_PASSWORD},
        headers={"X-Forwarded-For": "203.0.113.9"},
    )
    assert login_response.status_code == 200
    assert actions("login_success")[0][1] == "testclient"


@requires_database
def test_detras_de_un_proxy_de_confianza_se_registra_la_ip_del_cliente(
    settings: Settings, make_user: UserFactory
) -> None:
    make_user()
    configured = settings.model_copy(update={"trusted_proxies": ["testclient"]})
    with TestClient(create_app(configured)) as client:
        # El cliente intenta falsear su IP; nginx agrega la real al final.
        response = client.post(
            "/api/v1/auth/login",
            json={"email": "admin@example.com", "password": DEFAULT_PASSWORD},
            headers={"X-Forwarded-For": "198.51.100.1, 203.0.113.9"},
        )
    assert response.status_code == 200
    assert actions("login_success")[0][1] == "203.0.113.9"


def test_trusted_proxies_se_lee_separado_por_comas() -> None:
    settings = Settings(
        database_url="postgresql+asyncpg://u:p@localhost/db",
        jwt_secret="x" * 40,
        trusted_proxies="172.16.0.0/12, 10.0.0.0/8",
        _env_file=None,
    )
    assert settings.trusted_proxies == ["172.16.0.0/12", "10.0.0.0/8"]


# --- cabeceras de seguridad -----------------------------------------------------------------


def test_respuestas_de_la_api_llevan_cabeceras_de_seguridad(
    unreachable_settings: Settings,
) -> None:
    with TestClient(create_app(unreachable_settings)) as client:
        api = client.get("/api/v1/auth/me")
        health = client.get("/health")
        docs = client.get("/docs")
    assert api.status_code == 401
    for response in (api, health, docs):
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-frame-options"] == "DENY"
        assert response.headers["referrer-policy"] == "no-referrer"
        assert "strict-transport-security" not in response.headers
    assert api.headers["cache-control"] == "no-store"
    assert "default-src 'none'" in api.headers["content-security-policy"]
    assert "content-security-policy" not in docs.headers
    assert "cache-control" not in health.headers


def test_sobre_https_se_envia_hsts(unreachable_settings: Settings) -> None:
    with TestClient(create_app(unreachable_settings), base_url="https://testserver") as client:
        response = client.get("/health")
    assert response.headers["strict-transport-security"].startswith("max-age=")


def test_la_documentacion_se_puede_apagar(unreachable_settings: Settings) -> None:
    configured = unreachable_settings.model_copy(update={"api_docs": False})
    with TestClient(create_app(configured)) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404


# --- cambio de contraseña con una sesión ajena --------------------------------------------------


@requires_database
def test_probar_la_contrasena_actual_tambien_bloquea(
    strict_client: TestClient, make_user: UserFactory
) -> None:
    make_user()
    tokens = login(strict_client)

    def change(current: str) -> tuple[int, dict[str, object]]:
        response = strict_client.post(
            "/api/v1/auth/change-password",
            json={"current_password": current, "new_password": NEW_PASSWORD},
            headers=bearer(tokens),
        )
        return response.status_code, response.json()

    for _ in range(3):
        status, body = change(WRONG)
        assert status == 422
        assert body["error"]["code"] == "wrong_current_password"  # type: ignore[index]
    # Ni con la contraseña correcta se puede cambiar, ni entrar por el login.
    status, body = change(DEFAULT_PASSWORD)
    assert status == 429
    assert body["error"]["code"] == "too_many_attempts"  # type: ignore[index]
    assert attempt(strict_client, password=DEFAULT_PASSWORD)[0] == 429
    assert len(actions("password_change_failed")) == 3
    assert actions("password_change_failed")[0][0] == {"reason": "wrong_current_password"}
    assert len(actions("login_locked")) == 1
    assert not actions("password_changed")
