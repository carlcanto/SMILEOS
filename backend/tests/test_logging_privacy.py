"""Los errores inesperados de base de datos no llevan datos personales a los logs."""

import asyncio
import json
import logging

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.shared.db import create_engine
from app.shared.logging import JsonFormatter, configure_logging, redact
from tests.conftest import TEST_DATABASE_URL, requires_database

SECRET_EMAIL = "ana.secreta@example.com"
SECRET_NAME = "Ana Pérez Diagnóstico"


def _logged(exc: BaseException) -> str:
    record = logging.LogRecord("t", logging.ERROR, __file__, 1, "unhandled_error", None, None)
    record.exc_info = (type(exc), exc, exc.__traceback__)
    return json.dumps(json.loads(JsonFormatter().format(record)), ensure_ascii=False)


async def _errors() -> list[BaseException]:
    assert TEST_DATABASE_URL is not None
    engine = create_engine(TEST_DATABASE_URL)
    caught: list[BaseException] = []
    statements = [
        # Duplicado: Postgres pone el valor en "Key (email)=(...) already exists".
        "INSERT INTO t (email, nombre, edad) VALUES (:email, :nombre, 30)",
        # Restricción CHECK: "Failing row contains (...)" con toda la fila.
        "INSERT INTO t (email, nombre, edad) VALUES ('otro@example.com', :nombre, -1)",
        # Conversión inválida: el texto enviado aparece entre comillas.
        "SELECT CAST(:nombre AS uuid)",
    ]
    try:
        async with engine.connect() as conn:
            await conn.execute(
                text(
                    "CREATE TEMP TABLE t "
                    "(email text UNIQUE, nombre text, edad int CHECK (edad > 0))"
                )
            )
            await conn.execute(
                text("INSERT INTO t (email, nombre, edad) VALUES (:email, :nombre, 30)"),
                {"email": SECRET_EMAIL, "nombre": SECRET_NAME},
            )
            for statement in statements:
                try:
                    async with conn.begin_nested():
                        await conn.execute(
                            text(statement), {"email": SECRET_EMAIL, "nombre": SECRET_NAME}
                        )
                except DBAPIError as exc:
                    caught.append(exc)
    finally:
        await engine.dispose()
    return caught


@requires_database
def test_los_errores_de_base_no_llevan_valores_a_los_logs() -> None:
    errors = asyncio.run(_errors())
    assert len(errors) == 3
    for exc in errors:
        logged = _logged(exc)
        assert "SQL parameters hidden" in str(exc)
        assert SECRET_EMAIL not in logged
        assert SECRET_NAME not in logged
    assert "Key (email)=(…)" in _logged(errors[0])
    assert "Failing row contains (…)" in _logged(errors[1])


def test_redact_quita_valores_y_deja_columnas() -> None:
    message = (
        "DETAIL:  Key (document_id)=(8-123-456) already exists.\n"
        "DETAIL:  Failing row contains (1, Ana, Pérez, -1).\n"
        'invalid input syntax for type uuid: "Ana Pérez"\n'
        "invalid input for query argument $1: 'Ana Pérez' (invalid UUID 'Ana Pérez')\n"
        'DETAIL:  Key (patient_id)=(5f0c...) is not present in table "patients".'
    )
    cleaned = redact(message)
    for secret in ("8-123-456", "Ana", "Pérez", "5f0c"):
        assert secret not in cleaned
    assert "Key (document_id)=(…) already exists" in cleaned
    assert "Key (patient_id)=(…) is not present" in cleaned


def test_el_engine_oculta_los_parametros() -> None:
    engine = create_engine("postgresql+asyncpg://u:p@localhost/db")
    assert engine.sync_engine.hide_parameters is True
    asyncio.run(engine.dispose())


def test_la_traza_de_uvicorn_tambien_pasa_por_redact(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Uvicorn registra por su cuenta los 500 ("Exception in ASGI application"); con sus
    handlers de texto plano esa traza salía con los valores que copia Postgres."""
    import logging.config

    from uvicorn.config import LOGGING_CONFIG

    root = logging.getLogger()
    saved_root = (root.handlers[:], root.level)
    names = ("uvicorn", "uvicorn.error", "uvicorn.access")
    saved = {n: (logging.getLogger(n).handlers[:], logging.getLogger(n).propagate) for n in names}
    saved_disabled = logging.getLogger("uvicorn.access").disabled
    try:
        logging.config.dictConfig(LOGGING_CONFIG)
        configure_logging("INFO")
        try:
            raise ValueError(f'Key (email)=({SECRET_EMAIL}) already exists. "{SECRET_NAME}"')
        except ValueError:
            logging.getLogger("uvicorn.error").exception("Exception in ASGI application")
        err = capsys.readouterr().err
    finally:
        root.handlers, _ = saved_root
        root.setLevel(saved_root[1])
        for name, (handlers, propagate) in saved.items():
            logging.getLogger(name).handlers = handlers
            logging.getLogger(name).propagate = propagate
        logging.getLogger("uvicorn.access").disabled = saved_disabled
    assert "Exception in ASGI application" in err
    assert SECRET_EMAIL not in err and SECRET_NAME not in err
    assert "Key (email)=(…)" in err
