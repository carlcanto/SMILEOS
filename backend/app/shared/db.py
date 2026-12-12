"""Acceso a la base de datos: motor, sesiones y la base declarativa de los modelos."""

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

from fastapi import Request
from sqlalchemy import MetaData
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

if TYPE_CHECKING:
    from app.shared.config import Settings

# Nombres de restricciones predecibles: Alembic puede crearlas y borrarlas por nombre.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


# Sin estos límites el driver espera hasta 60 s para conectarse a una base que no contesta
# y una consulta puede quedarse colgada para siempre [POR CONFIRMAR, D-68].
CONNECT_TIMEOUT_SECONDS = 10.0
COMMAND_TIMEOUT_SECONDS = 30.0


def create_engine(
    database_url: str,
    *,
    connect_timeout: float = CONNECT_TIMEOUT_SECONDS,
    command_timeout: float = COMMAND_TIMEOUT_SECONDS,
) -> AsyncEngine:
    # hide_parameters: los errores de SQLAlchemy no incluyen los valores enviados (datos de
    # pacientes) en su mensaje ni, por tanto, en los logs.
    return create_async_engine(
        database_url,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"timeout": connect_timeout, "command_timeout": command_timeout},
    )


def engine_for(settings: "Settings") -> AsyncEngine:
    """El motor de la API y del worker, con los tiempos de espera de la configuración."""
    return create_engine(
        settings.database_url,
        connect_timeout=settings.database_connect_timeout_seconds,
        command_timeout=settings.database_command_timeout_seconds,
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Dependencia de FastAPI: una sesión por petición.

    No hace ``commit`` por su cuenta: quien ejecuta el caso de uso decide cuándo
    confirmar la transacción.
    """
    factory: async_sessionmaker[AsyncSession] = request.app.state.session_factory
    async with factory() as session:
        yield session
