"""S9: el respaldo de la base se puede restaurar (deploy/respaldos).

Corre los scripts reales en modo --local contra la base de pruebas. Se omite si esta
computadora no tiene los binarios de Postgres de la misma versión mayor que el servidor.
"""

import asyncio
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from tests.conftest import (
    TEST_DATABASE_URL,
    UserFactory,
    bearer,
    login,
    requires_database,
    run_sql,
)
from tests.test_patients import patient_body

SCRIPTS = Path(__file__).resolve().parents[2] / "deploy" / "respaldos"
TARGET_DB = "smileos_restauracion_prueba"


def _client_major() -> int | None:
    if shutil.which("pg_dump") is None or shutil.which("pg_restore") is None:
        return None
    output = subprocess.run(["pg_dump", "--version"], capture_output=True, text=True).stdout
    match = re.search(r"(\d+)", output)
    return int(match.group(1)) if match else None


def _admin_sql(sql: str) -> None:
    """CREATE/DROP DATABASE no corren dentro de una transacción."""
    assert TEST_DATABASE_URL is not None

    async def execute() -> None:
        engine = create_async_engine(TEST_DATABASE_URL, isolation_level="AUTOCOMMIT")
        try:
            async with engine.connect() as connection:
                await connection.execute(text(sql))
        finally:
            await engine.dispose()

    asyncio.run(execute())


def _server_major() -> int:
    return int(run_sql("SHOW server_version_num")[0][0]) // 10000


def _pg_env(database: str | None = None) -> dict[str, str]:
    assert TEST_DATABASE_URL is not None
    url = make_url(TEST_DATABASE_URL)
    return {
        **os.environ,
        "PGHOST": url.host or "localhost",
        "PGPORT": str(url.port or 5432),
        "PGUSER": url.username or "",
        "PGPASSWORD": url.password or "",
        "PGDATABASE": database or url.database or "",
    }


def _run(script: str, *args: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SCRIPTS / script), "--local", *args],
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
    )


def _counts(text: str) -> dict[str, int]:
    pairs = (line.split("|") for line in text.splitlines() if "|" in line)
    return {table: int(rows) for table, rows in pairs}


@pytest.fixture
def pg_tools() -> None:
    # En CI (REQUIRE_PG_TOOLS=1) la falta de herramientas es un error: la restauración
    # tiene que quedar probada en cada corrida, no saltada.
    stop = pytest.fail if os.environ.get("REQUIRE_PG_TOOLS") == "1" else pytest.skip
    major = _client_major()
    if major is None:
        stop("No están pg_dump y pg_restore")
    if major != _server_major():
        stop("pg_dump no es de la misma versión mayor que el servidor")


@requires_database
def test_respaldo_se_verifica_y_se_restaura_completo(
    pg_tools: None, client: TestClient, make_user: UserFactory, tmp_path: Path
) -> None:
    make_user()
    tokens = login(client)
    created = client.post(
        "/api/v1/patients", json=patient_body(first_name="Ana"), headers=bearer(tokens)
    )
    assert created.status_code == 201, created.text
    source = _counts(
        "\n".join(
            f"{table}|{run_sql(f'SELECT count(*) FROM public.{table}')[0][0]}"
            for (table,) in run_sql(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1"
            )
        )
    )
    assert source["patients"] == 1 and source["audit_log"] >= 2

    env = {**_pg_env(), "BACKUP_DIR": str(tmp_path)}
    backup = _run("respaldar.sh", env=env)
    assert backup.returncode == 0, backup.stderr
    dump = Path(backup.stdout.strip())
    assert (
        dump.exists() and (tmp_path / f"suma-{dump.stem.removeprefix('smileos-')}.sha256").exists()
    )

    verified = _run("verificar-restauracion.sh", str(dump), env=env)
    assert verified.returncode == 0, verified.stderr
    assert _counts(verified.stdout) == source

    # Restauración real sobre otra base, como si fuera la de la clínica.
    _admin_sql(f"DROP DATABASE IF EXISTS {TARGET_DB} WITH (FORCE)")
    _admin_sql(f"CREATE DATABASE {TARGET_DB}")
    try:
        refused = _run("restaurar.sh", str(dump), env=_pg_env(TARGET_DB))
        assert refused.returncode == 2  # sin --si no hace nada
        restored = _run("restaurar.sh", "--si", str(dump), env=_pg_env(TARGET_DB))
        assert restored.returncode == 0, restored.stderr
        check = subprocess.run(
            ["psql", "-X", "-At", "-c", "UPDATE audit_log SET action = 'x'"],
            capture_output=True,
            text=True,
            env=_pg_env(TARGET_DB),
        )
        # La bitácora restaurada sigue protegida por su disparador.
        assert check.returncode != 0
        patients = subprocess.run(
            ["psql", "-X", "-At", "-c", "SELECT first_name FROM patients"],
            capture_output=True,
            text=True,
            env=_pg_env(TARGET_DB),
        )
        assert patients.stdout.strip() == "Ana"

        # Segunda restauración sobre la misma base, ya con datos cambiados:
        # es el caso real (volver al respaldo de anoche). Los datos vuelven a los del respaldo.
        changed = subprocess.run(
            [
                "psql",
                "-X",
                "-At",
                "-v",
                "ON_ERROR_STOP=1",
                "-c",
                "UPDATE patients SET first_name = 'Cambiada'",
            ],
            capture_output=True,
            text=True,
            env=_pg_env(TARGET_DB),
        )
        assert changed.returncode == 0, changed.stderr
        again = _run("restaurar.sh", "--si", str(dump), env=_pg_env(TARGET_DB))
        assert again.returncode == 0, again.stderr
        patients = subprocess.run(
            ["psql", "-X", "-At", "-c", "SELECT first_name FROM patients"],
            capture_output=True,
            text=True,
            env=_pg_env(TARGET_DB),
        )
        assert patients.stdout.strip() == "Ana"
    finally:
        _admin_sql(f"DROP DATABASE IF EXISTS {TARGET_DB} WITH (FORCE)")


@requires_database
def test_un_respaldo_alterado_no_pasa_la_verificacion(
    pg_tools: None, clean_database: None, tmp_path: Path
) -> None:
    env = {**_pg_env(), "BACKUP_DIR": str(tmp_path)}
    backup = _run("respaldar.sh", env=env)
    assert backup.returncode == 0, backup.stderr
    dump = Path(backup.stdout.strip())
    with dump.open("ab") as handle:
        handle.write(b"x")
    verified = _run("verificar-restauracion.sh", str(dump), env=env)
    assert verified.returncode != 0


@requires_database
def test_se_conservan_solo_los_ultimos_respaldos(
    pg_tools: None, clean_database: None, tmp_path: Path
) -> None:
    env = {**_pg_env(), "BACKUP_DIR": str(tmp_path), "BACKUP_KEEP": "2"}
    for number in range(3):
        old = tmp_path / f"smileos-20200101-00000{number}.dump"
        old.write_bytes(b"viejo")
        (tmp_path / f"suma-20200101-00000{number}.sha256").write_text("x")
    backup = _run("respaldar.sh", env=env)
    assert backup.returncode == 0, backup.stderr
    dumps = sorted(path.name for path in tmp_path.glob("smileos-*.dump"))
    assert len(dumps) == 2
    assert dumps[0] == "smileos-20200101-000002.dump"
    assert sorted(path.name for path in tmp_path.glob("suma-*")) == sorted(
        f"suma-{name.removeprefix('smileos-').removesuffix('.dump')}.sha256" for name in dumps
    )
