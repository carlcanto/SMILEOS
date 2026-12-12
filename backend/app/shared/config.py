"""Configuración leída solo de variables de entorno.

El mismo código corre en el perfil ``local`` (clínica) y en el perfil ``cloud``
(presentación); lo único que cambia son estas variables.
"""

from functools import lru_cache
from typing import Annotated, Literal, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from app.shared.clinic_time import DEFAULT_CLINIC_TIMEZONE

SUPABASE_HOST_SUFFIXES = (".supabase.com", ".supabase.co")
ASYNCPG_PREFIX = "postgresql+asyncpg://"


def normalize_database_url(value: str) -> str:
    """Acepta la cadena de conexión tal como la entregan Supabase, Render o Prisma.

    - ``postgresql://`` y ``postgres://`` se convierten al driver asíncrono.
    - ``sslmode=`` (libpq) pasa a ``ssl=`` (asyncpg) y se descarta ``pgbouncer=true``.
    - Un host de Supabase sin ``ssl`` usa ``ssl=require``: el tráfico va cifrado.
    - El *Transaction pooler* de Supabase (puerto 6543) no admite sentencias preparadas,
      que SQLAlchemy usa siempre: se rechaza con un mensaje claro en vez de fallar luego.
    """
    for prefix in ("postgresql://", "postgres://"):
        if value.startswith(prefix):
            value = ASYNCPG_PREFIX + value[len(prefix) :]
    if not value.startswith(ASYNCPG_PREFIX):
        return value
    try:
        url = make_url(value)
    except ArgumentError as error:
        raise ValueError("DATABASE_URL no tiene un formato válido") from error

    host = url.host or ""
    is_supabase = host.endswith(SUPABASE_HOST_SUFFIXES)
    if is_supabase and host.endswith(".pooler.supabase.com") and url.port == 6543:
        raise ValueError(
            "DATABASE_URL usa el Transaction pooler de Supabase (puerto 6543), que no admite "
            "sentencias preparadas. Use el Session pooler (puerto 5432) desde el botón Connect."
        )

    query = dict(url.query)
    changed = False
    if "sslmode" in query:
        query["ssl"] = query.pop("sslmode")
        changed = True
    if "pgbouncer" in query:
        del query["pgbouncer"]
        changed = True
    if is_supabase and "ssl" not in query:
        query["ssl"] = "require"
        changed = True
    if not changed:
        return value
    return url.set(query=query).render_as_string(hide_password=False)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_profile: Literal["local", "cloud"] = "local"
    database_url: str
    # Cuánto esperar a la base antes de responder 503 [POR CONFIRMAR, D-68].
    database_connect_timeout_seconds: float = Field(default=10.0, gt=0)
    database_command_timeout_seconds: float = Field(default=30.0, gt=0)
    # Lista separada por comas. Solo hace falta en la nube (Vercel y Render
    # tienen orígenes distintos); en local nginx sirve todo desde un origen.
    cors_origins: Annotated[list[str], NoDecode] = []
    storage_backend: Literal["local", "supabase"] = "local"
    storage_local_path: str = "/srv/uploads"
    # Supabase Storage (perfil nube). La clave de servicio nunca llega al navegador.
    supabase_url: str | None = None
    supabase_service_role_key: SecretStr | None = None
    storage_bucket: str = "smileos-images"
    max_upload_mb: int = 20
    log_level: str = "INFO"
    worker_poll_seconds: float = 30.0
    # Corre el procesamiento de la cola dentro de la API, para la nube sin proceso worker
    # (Render Free) [POR CONFIRMAR, D-40]. Con SKIP LOCKED no hay envíos dobles aunque
    # también corra el worker.
    worker_in_api: bool = False
    worker_batch_size: int = 50
    notification_max_attempts: int = 20
    notification_retry_base_seconds: float = 30.0
    notification_retry_max_seconds: float = 1800.0
    # Correo (SMTP). Sin SMTP_HOST el canal de correo queda apagado y solo salen las
    # alertas en pantalla.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from: str | None = None
    smtp_starttls: bool = True
    smtp_ssl: bool = False
    smtp_timeout_seconds: float = 15.0
    # Zona horaria de la clínica: define qué es "un día" en la agenda y su horario.
    clinic_timezone: str = DEFAULT_CLINIC_TIMEZONE
    # Encabezado de los comprobantes de pago [POR CONFIRMAR, D-30].
    clinic_name: str = "Clínica dental"
    clinic_tax_id: str | None = None
    clinic_address: str | None = None
    clinic_phone: str | None = None
    # Firma de los tokens de acceso. Obligatorio y distinto en cada instalación.
    jwt_secret: str
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    # Límite de intentos de login [POR CONFIRMAR, D-49]. Una cuenta se bloquea tras
    # LOGIN_MAX_FAILURES fallos dentro de LOGIN_WINDOW_MINUTES; una IP, tras
    # LOGIN_IP_MAX_FAILURES (más alto: en la clínica todos comparten la red).
    login_max_failures: int = Field(default=5, ge=1)
    login_ip_max_failures: int = Field(default=30, ge=1)
    login_window_minutes: int = Field(default=15, ge=1)
    login_lockout_minutes: int = Field(default=15, ge=1)
    # Proxies cuyas cabeceras X-Forwarded-For / X-Forwarded-Proto se creen (IPs o redes,
    # separadas por comas). Vacío: se usa la IP de la conexión. En local es la red de
    # Docker (nginx); en Render, "*" porque solo se llega a la API a través de su proxy.
    trusted_proxies: Annotated[list[str], NoDecode] = []
    # Publica /docs y /openapi.json [POR CONFIRMAR, D-53].
    api_docs: bool = True
    # Registrar en la bitácora cada lectura de la ficha clínica (quién vio qué paciente).
    # Apagado por defecto [POR CONFIRMAR, D-06].
    audit_reads: bool = False
    # Funciones que el frontend consulta en GET /api/v1/config/public.
    feature_patient_portal: bool = False
    # Aplica las migraciones al arrancar la API. Pensado para la nube, donde no hay una
    # terminal para correr `alembic`: basta apuntar DATABASE_URL a cualquier base vacía.
    run_migrations_on_start: bool = False
    # Si la base no tiene usuarios, crea este administrador al arrancar. Opcionales, pero
    # se definen las tres juntas. Una vez entrado al sistema conviene borrarlas.
    bootstrap_admin_email: str | None = None
    bootstrap_admin_name: str | None = None
    bootstrap_admin_password: str | None = None

    @model_validator(mode="after")
    def bootstrap_admin_is_all_or_nothing(self) -> Self:
        given = [
            self.bootstrap_admin_email,
            self.bootstrap_admin_name,
            self.bootstrap_admin_password,
        ]
        if any(given) and not all(given):
            raise ValueError(
                "BOOTSTRAP_ADMIN_EMAIL, BOOTSTRAP_ADMIN_NAME y BOOTSTRAP_ADMIN_PASSWORD "
                "se definen las tres juntas o ninguna"
            )
        return self

    @field_validator("jwt_secret")
    @classmethod
    def jwt_secret_is_long_enough(cls, value: str) -> str:
        if len(value) < 32:
            raise ValueError("JWT_SECRET debe tener al menos 32 caracteres")
        return value

    @field_validator("clinic_timezone")
    @classmethod
    def clinic_timezone_exists(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(
                "CLINIC_TIMEZONE debe ser una zona horaria válida, como America/Panama"
            ) from None
        return value

    @field_validator("database_url")
    @classmethod
    def use_asyncpg_driver(cls, value: str) -> str:
        return normalize_database_url(value)

    @field_validator("cors_origins", "trusted_proxies", mode="before")
    @classmethod
    def split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
