import asyncio
from uuid import uuid4

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from argon2 import PasswordHasher as Argon2
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import create_app
from app.modules.agenda.infrastructure import orm as _agenda_orm  # noqa: F401
from app.modules.audit.infrastructure import orm as _audit_orm  # noqa: F401
from app.modules.clinical.infrastructure import orm as _clinical_orm  # noqa: F401
from app.modules.finance.infrastructure import orm as _finance_orm  # noqa: F401
from app.modules.identity.infrastructure import orm as _identity_orm  # noqa: F401
from app.modules.imaging.infrastructure import orm as _imaging_orm  # noqa: F401
from app.modules.inventory.infrastructure import orm as _inventory_orm  # noqa: F401
from app.modules.notifications.infrastructure import orm as _notifications_orm  # noqa: F401
from app.modules.patients.infrastructure import orm as _patients_orm  # noqa: F401
from app.shared.config import Settings
from app.shared.db import Base, create_engine
from tests.conftest import (
    DEFAULT_PASSWORD,
    TEST_DATABASE_URL,
    alembic_config,
    login,
    migrate,
    requires_database,
    run_sql,
)

HEAD = ScriptDirectory.from_config(alembic_config()).get_current_head()


def current_versions(url: str) -> list[str]:
    async def query() -> list[str]:
        engine = create_engine(url)
        try:
            async with engine.connect() as connection:
                rows = await connection.execute(text("SELECT version_num FROM alembic_version"))
                return [row[0] for row in rows]
        finally:
            await engine.dispose()

    return asyncio.run(query())


@requires_database
def test_las_migraciones_suben_y_bajan(monkeypatch: pytest.MonkeyPatch) -> None:
    assert TEST_DATABASE_URL is not None
    try:
        migrate("up", "head", monkeypatch)
        assert current_versions(TEST_DATABASE_URL) == [HEAD]
        # Con datos de cada rol, también el de soporte, la base sigue pudiendo bajar.
        user_id = uuid4()
        run_sql(
            "INSERT INTO users (id, email, full_name, password_hash)"
            " VALUES (:id, 'soporte-baja@clinica.test', 'Soporte', 'x')",
            id=user_id,
        )
        run_sql("INSERT INTO user_roles (user_id, role_code) VALUES (:id, 'soporte')", id=user_id)
        migrate("down", "base", monkeypatch)
        assert current_versions(TEST_DATABASE_URL) == []
    finally:
        # Las demás pruebas esperan la base en la última migración.
        migrate("up", "head", monkeypatch)


@requires_database
def test_los_modelos_coinciden_con_las_migraciones(migrated_database: None) -> None:
    """Si alguien cambia un modelo y olvida la migración, esta prueba falla."""
    assert TEST_DATABASE_URL is not None

    async def diff() -> list[object]:
        engine = create_engine(TEST_DATABASE_URL)
        try:
            async with engine.connect() as connection:
                return await connection.run_sync(
                    lambda sync: list(
                        compare_metadata(MigrationContext.configure(sync), Base.metadata)
                    )
                )
        finally:
            await engine.dispose()

    assert asyncio.run(diff()) == []


@requires_database
def test_una_base_de_main_con_usuarios_sube_a_la_ultima(
    monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    """La base de quien ya usa ``main`` (migración 0003, con usuarios) sube sin perderlos y
    el usuario entra con la misma contraseña."""
    assert TEST_DATABASE_URL is not None
    user_id = uuid4()
    password_hash = Argon2().hash(DEFAULT_PASSWORD)
    try:
        migrate("down", "base", monkeypatch)
        migrate("up", "0003", monkeypatch)
        run_sql(
            "INSERT INTO users (id, email, full_name, password_hash)"
            " VALUES (:id, 'vieja@clinica.test', 'Usuaria de main', :hash)",
            id=user_id,
            hash=password_hash,
        )
        run_sql("INSERT INTO user_roles (user_id, role_code) VALUES (:id, 'admin')", id=user_id)
        migrate("up", "head", monkeypatch)
        assert current_versions(TEST_DATABASE_URL) == [HEAD]
        assert run_sql("SELECT role_code FROM user_roles WHERE user_id = :id", id=user_id) == [
            ("admin",)
        ]
        with TestClient(create_app(settings)) as client:
            body = login(client, "vieja@clinica.test")
            me = client.get(
                "/api/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"}
            )
        assert me.status_code == 200, me.text
        assert me.json()["email"] == "vieja@clinica.test"
    finally:
        migrate("down", "base", monkeypatch)
        migrate("up", "head", monkeypatch)
