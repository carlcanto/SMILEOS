import hashlib
import hmac
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import case, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.domain.entities import Gender, RefreshToken, Role, User
from app.modules.identity.infrastructure.orm import (
    LoginThrottleRecord,
    RefreshTokenRecord,
    UserRecord,
    UserRoleRecord,
)
from app.shared.domain import DomainError


def _to_user(record: UserRecord) -> User:
    return User(
        id=record.id,
        email=record.email,
        full_name=record.full_name,
        password_hash=record.password_hash,
        is_active=record.is_active,
        roles=frozenset(Role(link.role_code) for link in record.role_links),
        created_at=record.created_at,
        last_login_at=record.last_login_at,
        gender=Gender(record.gender) if record.gender else None,
    )


class SqlUserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, user_id: UUID) -> User | None:
        record = await self._session.get(UserRecord, user_id)
        return _to_user(record) if record else None

    async def get_by_email(self, email: str) -> User | None:
        record = await self._session.scalar(select(UserRecord).where(UserRecord.email == email))
        return _to_user(record) if record else None

    async def add(self, user: User) -> None:
        record = UserRecord(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            gender=user.gender.value if user.gender else None,
            password_hash=user.password_hash,
            is_active=user.is_active,
            created_at=user.created_at,
            last_login_at=user.last_login_at,
        )
        record.role_links = [
            UserRoleRecord(user_id=user.id, role_code=role.value) for role in user.roles
        ]
        self._session.add(record)
        try:
            await self._session.flush()
        except IntegrityError as error:
            # Dos altas simultáneas con el mismo correo: la llave única de la base decide.
            await self._session.rollback()
            if "uq_users_email" in str(error.orig):
                raise DomainError(
                    "email_already_exists", "Ya existe un usuario con ese correo."
                ) from error
            raise

    async def save(self, user: User) -> None:
        record = await self._session.get(UserRecord, user.id)
        if record is None:
            raise LookupError(f"Usuario {user.id} no existe")
        record.email = user.email
        record.full_name = user.full_name
        record.gender = user.gender.value if user.gender else None
        record.password_hash = user.password_hash
        record.is_active = user.is_active
        record.last_login_at = user.last_login_at
        wanted = {role.value for role in user.roles}
        for link in list(record.role_links):
            if link.role_code not in wanted:
                record.role_links.remove(link)
        present = {link.role_code for link in record.role_links}
        for code in wanted - present:
            record.role_links.append(UserRoleRecord(user_id=record.id, role_code=code))
        await self._session.flush()

    async def list_page(
        self, *, page: int, per_page: int, active: bool | None
    ) -> tuple[list[User], int]:
        query = select(UserRecord)
        if active is not None:
            query = query.where(UserRecord.is_active.is_(active))
        total = await self._session.scalar(select(func.count()).select_from(query.subquery()))
        rows = await self._session.scalars(
            query.order_by(UserRecord.created_at, UserRecord.id)
            .limit(per_page)
            .offset((page - 1) * per_page)
        )
        return [_to_user(record) for record in rows], total or 0

    async def lock_active_admins(self) -> list[UUID]:
        rows = await self._session.scalars(
            select(UserRecord.id)
            .join(UserRoleRecord, UserRoleRecord.user_id == UserRecord.id)
            .where(UserRoleRecord.role_code == Role.ADMIN.value, UserRecord.is_active.is_(True))
            .with_for_update(of=UserRecord)
        )
        return list(rows)


class SqlRefreshTokenRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, token: RefreshToken) -> None:
        self._session.add(
            RefreshTokenRecord(
                id=token.id,
                user_id=token.user_id,
                token_hash=token.token_hash,
                expires_at=token.expires_at,
                revoked_at=token.revoked_at,
            )
        )
        await self._session.flush()

    async def get_by_hash(self, token_hash: str) -> RefreshToken | None:
        record = await self._session.scalar(
            select(RefreshTokenRecord).where(RefreshTokenRecord.token_hash == token_hash)
        )
        if record is None:
            return None
        return RefreshToken(
            id=record.id,
            user_id=record.user_id,
            token_hash=record.token_hash,
            expires_at=record.expires_at,
            revoked_at=record.revoked_at,
        )

    async def revoke(self, token_id: UUID, at: datetime) -> bool:
        # La condición sobre revoked_at hace la revocación atómica: si dos peticiones
        # llegan a la vez, la segunda espera el bloqueo de la fila y ya no la revoca.
        revoked = await self._session.scalar(
            update(RefreshTokenRecord)
            .where(RefreshTokenRecord.id == token_id, RefreshTokenRecord.revoked_at.is_(None))
            .values(revoked_at=at)
            .returning(RefreshTokenRecord.id)
        )
        return revoked is not None

    async def revoke_all_for_user(self, user_id: UUID, at: datetime) -> None:
        await self._session.execute(
            update(RefreshTokenRecord)
            .where(RefreshTokenRecord.user_id == user_id, RefreshTokenRecord.revoked_at.is_(None))
            .values(revoked_at=at)
        )


class SqlLoginThrottle:
    """Contadores en Postgres: sirven igual con una o varias instancias de la API."""

    # Filas sin movimiento por más de esto se borran al registrar un fallo.
    STALE_AFTER = timedelta(days=1)

    def __init__(self, session: AsyncSession, secret: bytes) -> None:
        self._session = session
        self._secret = secret

    def _hash(self, key: str) -> str:
        return hmac.new(self._secret, key.encode(), hashlib.sha256).hexdigest()

    async def blocked_until(self, keys: list[str], now: datetime) -> datetime | None:
        hashes = [self._hash(key) for key in keys]
        result = await self._session.execute(
            select(func.max(LoginThrottleRecord.locked_until)).where(
                LoginThrottleRecord.key_hash.in_(hashes),
                LoginThrottleRecord.locked_until > now,
            )
        )
        return result.scalar_one_or_none()

    async def register_failure(
        self, key: str, *, now: datetime, max_failures: int, window: timedelta, lockout: timedelta
    ) -> datetime | None:
        table = LoginThrottleRecord.__table__
        await self._session.execute(
            delete(LoginThrottleRecord).where(
                LoginThrottleRecord.updated_at < now - self.STALE_AFTER,
                or_(
                    LoginThrottleRecord.locked_until.is_(None),
                    LoginThrottleRecord.locked_until < now,
                ),
            )
        )
        window_expired = table.c.window_started_at <= now - window
        statement = (
            pg_insert(LoginThrottleRecord)
            .values(
                key_hash=self._hash(key),
                failures=1,
                window_started_at=now,
                locked_until=None,
                updated_at=now,
            )
            .on_conflict_do_update(
                index_elements=[table.c.key_hash],
                set_={
                    "failures": case((window_expired, 1), else_=table.c.failures + 1),
                    "window_started_at": case(
                        (window_expired, now), else_=table.c.window_started_at
                    ),
                    "updated_at": now,
                },
            )
            .returning(table.c.failures)
        )
        failures = (await self._session.execute(statement)).scalar_one()
        if failures < max_failures:
            return None
        locked_until = now + lockout
        # La fila queda bloqueada por el INSERT ... ON CONFLICT hasta el commit.
        await self._session.execute(
            update(LoginThrottleRecord)
            .where(LoginThrottleRecord.key_hash == self._hash(key))
            .values(failures=0, window_started_at=now, locked_until=locked_until)
        )
        return locked_until

    async def clear(self, key: str) -> None:
        await self._session.execute(
            delete(LoginThrottleRecord).where(LoginThrottleRecord.key_hash == self._hash(key))
        )
