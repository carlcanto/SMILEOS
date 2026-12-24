from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID


class Role(StrEnum):
    ADMIN = "admin"
    ODONTOLOGO = "odontologo"
    RECEPCION = "recepcion"
    SOPORTE = "soporte"


class Gender(StrEnum):
    MASCULINO = "masculino"
    FEMENINO = "femenino"


ROLE_DESCRIPTIONS: dict[Role, str] = {
    Role.ADMIN: "Administra usuarios, configuración, reportes y auditoría.",
    Role.ODONTOLOGO: "Atiende pacientes y gestiona el expediente clínico.",
    Role.RECEPCION: "Registra pacientes, agenda citas y cobra.",
    Role.SOPORTE: "Brinda soporte técnico al sistema.",
}


@dataclass
class User:
    id: UUID
    email: str
    full_name: str
    password_hash: str
    is_active: bool
    roles: frozenset[Role]
    created_at: datetime
    last_login_at: datetime | None = None
    gender: Gender | None = None

    def has_any_role(self, *roles: Role) -> bool:
        return bool(self.roles & set(roles))


@dataclass(frozen=True)
class RefreshToken:
    """Token de refresco guardado solo como hash; se rota en cada uso."""

    id: UUID
    user_id: UUID
    token_hash: str
    expires_at: datetime
    revoked_at: datetime | None = None


@dataclass(frozen=True)
class LoginLimits:
    """Política de intentos de login [POR CONFIRMAR, D-49]."""

    max_failures: int
    ip_max_failures: int
    window: timedelta
    lockout: timedelta
    # El límite por IP solo tiene sentido si la IP es la del cliente. Sin proxies de
    # confianza la API ve la IP de nginx o de Render, común a todos: 30 fallos de cualquiera
    # bloquearían el login de toda la clínica. Por eso se activa con TRUSTED_PROXIES.
    per_ip: bool = True


def account_key(email: str) -> str:
    return f"account:{email}"


def ip_key(ip: str) -> str:
    return f"ip:{ip}"
