"""Altas simultáneas con el mismo dato único: la base deja entrar una y las demás reciben 409.

Cubre usuarios (correo) y consultorios (nombre sin distinguir mayúsculas). Los pacientes
(cédula) están en ``test_patients.py`` y los cobros en ``test_finance.py``.
"""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.agenda.composition import make_create_room
from app.modules.identity.composition import build_runtime, make_create_user
from app.modules.identity.domain.entities import Role
from app.shared.config import Settings
from app.shared.db import create_engine, create_session_factory
from app.shared.domain import DomainError, RequestContext
from tests.conftest import TEST_DATABASE_URL, UserFactory, requires_database, run_sql

Attempt = Callable[[AsyncSession, int], Awaitable[Any]]


def at_once(attempt: Attempt, times: int) -> list[Any]:
    """Corre ``attempt`` varias veces a la vez, cada una con su propia sesión."""
    assert TEST_DATABASE_URL is not None
    database_url = TEST_DATABASE_URL

    async def run() -> list[Any]:
        engine = create_engine(database_url)
        factory = create_session_factory(engine)

        async def one(index: int) -> Any:
            async with factory() as session:
                return await attempt(session, index)

        try:
            return list(
                await asyncio.gather(*(one(i) for i in range(times)), return_exceptions=True)
            )
        finally:
            await engine.dispose()

    return asyncio.run(run())


def only_one_wins(results: list[Any], code: str) -> None:
    failures = [r for r in results if isinstance(r, BaseException)]
    assert len(results) - len(failures) == 1, results
    assert all(isinstance(f, DomainError) and f.code == code for f in failures), failures


@requires_database
def test_cinco_altas_a_la_vez_con_el_mismo_correo_dejan_un_usuario(
    settings: Settings, clean_database: None
) -> None:
    runtime = build_runtime(settings)

    async def attempt(session: AsyncSession, index: int) -> Any:
        return await make_create_user(session, runtime).execute(
            None,
            # El correo se normaliza: mayúsculas distintas siguen siendo el mismo.
            email="Misma.Persona@Example.com" if index % 2 else "misma.persona@example.com",
            full_name=f"Persona {index}",
            password="Clave-segura-2026",
            roles=[Role.RECEPCION],
            ctx=RequestContext(),
        )

    only_one_wins(at_once(attempt, 5), "email_already_exists")
    assert run_sql("SELECT count(*) FROM users WHERE email = 'misma.persona@example.com'") == [(1,)]


@requires_database
def test_cinco_altas_a_la_vez_del_mismo_consultorio_dejan_uno(make_user: UserFactory) -> None:
    make_user("admin@example.com", roles=(Role.ADMIN,))
    actor = run_sql("SELECT id FROM users WHERE email = 'admin@example.com'")[0][0]
    names = ["Sillón 1", "SILLÓN 1", "sillón 1", "Sillón 1", "SILLÓN 1"]

    async def attempt(session: AsyncSession, index: int) -> Any:
        return await make_create_room(session).execute(actor, names[index], RequestContext())

    only_one_wins(at_once(attempt, 5), "room_name_exists")
    assert run_sql("SELECT count(*) FROM rooms WHERE lower(name) = 'sillón 1'") == [(1,)]
