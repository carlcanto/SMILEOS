from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response

from app.modules.identity.api.dependencies import (
    AdminUser,
    ContextDep,
    CurrentUser,
    RuntimeDep,
    SessionDep,
)
from app.modules.identity.api.schemas import (
    ChangePasswordRequest,
    CreateUserRequest,
    DentistOut,
    LoginRequest,
    RefreshRequest,
    ResetPasswordRequest,
    RoleOut,
    TokenResponse,
    UpdateUserRequest,
    UserOut,
)
from app.modules.identity.composition import (
    make_change_password,
    make_create_user,
    make_list_users,
    make_login,
    make_logout,
    make_refresh,
    make_reset_password,
    make_set_user_active,
    make_unlock_login,
    make_update_user,
)
from app.modules.identity.domain.entities import ROLE_DESCRIPTIONS, Role
from app.shared.schemas import Page

router = APIRouter(prefix="/api/v1")

auth = APIRouter(prefix="/auth", tags=["sesion"])
users = APIRouter(prefix="/users", tags=["usuarios"])
roles = APIRouter(prefix="/roles", tags=["usuarios"])
directory = APIRouter(prefix="/directory", tags=["directorio"])


@auth.post("/login", summary="Iniciar sesión")
async def login(
    body: LoginRequest, session: SessionDep, runtime: RuntimeDep, ctx: ContextDep
) -> TokenResponse:
    result = await make_login(session, runtime).execute(body.email, body.password, ctx)
    return TokenResponse.from_session(result)


@auth.post("/refresh", summary="Renovar la sesión")
async def refresh(
    body: RefreshRequest, session: SessionDep, runtime: RuntimeDep, ctx: ContextDep
) -> TokenResponse:
    result = await make_refresh(session, runtime).execute(body.refresh_token, ctx)
    return TokenResponse.from_session(result)


@auth.post("/logout", summary="Cerrar sesión", status_code=204)
async def logout(
    body: RefreshRequest,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
    ctx: ContextDep,
) -> Response:
    await make_logout(session, runtime).execute(user, body.refresh_token, ctx)
    return Response(status_code=204)


@auth.get("/me", summary="Consultar el usuario de la sesión")
async def me(user: CurrentUser) -> UserOut:
    return UserOut.from_user(user)


@auth.post("/change-password", summary="Cambiar la contraseña propia", status_code=204)
async def change_password(
    body: ChangePasswordRequest,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
    ctx: ContextDep,
) -> Response:
    await make_change_password(session, runtime).execute(
        user, body.current_password, body.new_password, ctx
    )
    return Response(status_code=204)


@users.get("", summary="Listar usuarios")
async def list_users(
    _: AdminUser,
    session: SessionDep,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 20,
    active: bool | None = None,
) -> Page[UserOut]:
    items, total = await make_list_users(session).execute(
        page=page, per_page=per_page, active=active
    )
    return Page(
        items=[UserOut.from_user(user) for user in items],
        total=total,
        page=page,
        per_page=per_page,
    )


@users.post("", summary="Crear un usuario", status_code=201)
async def create_user(
    body: CreateUserRequest,
    admin: AdminUser,
    session: SessionDep,
    runtime: RuntimeDep,
    ctx: ContextDep,
) -> UserOut:
    user = await make_create_user(session, runtime).execute(
        admin,
        email=body.email,
        full_name=body.full_name,
        password=body.password,
        roles=body.roles,
        gender=body.gender,
        ctx=ctx,
    )
    return UserOut.from_user(user)


@users.patch("/{user_id}", summary="Editar un usuario")
async def update_user(
    user_id: UUID,
    body: UpdateUserRequest,
    admin: AdminUser,
    session: SessionDep,
    runtime: RuntimeDep,
    ctx: ContextDep,
) -> UserOut:
    user = await make_update_user(session, runtime).execute(
        admin,
        user_id,
        full_name=body.full_name,
        roles=frozenset(body.roles) if body.roles is not None else None,
        gender=body.gender,
        ctx=ctx,
    )
    return UserOut.from_user(user)


@users.post("/{user_id}/deactivate", summary="Desactivar un usuario")
async def deactivate_user(
    user_id: UUID, admin: AdminUser, session: SessionDep, runtime: RuntimeDep, ctx: ContextDep
) -> UserOut:
    user = await make_set_user_active(session, runtime).execute(
        admin, user_id, active=False, ctx=ctx
    )
    return UserOut.from_user(user)


@users.post("/{user_id}/activate", summary="Activar un usuario")
async def activate_user(
    user_id: UUID, admin: AdminUser, session: SessionDep, runtime: RuntimeDep, ctx: ContextDep
) -> UserOut:
    user = await make_set_user_active(session, runtime).execute(
        admin, user_id, active=True, ctx=ctx
    )
    return UserOut.from_user(user)


@users.post(
    "/{user_id}/reset-password",
    summary="Asignar una contraseña nueva a un usuario",
    status_code=204,
)
async def reset_password(
    user_id: UUID,
    body: ResetPasswordRequest,
    admin: AdminUser,
    session: SessionDep,
    runtime: RuntimeDep,
    ctx: ContextDep,
) -> Response:
    await make_reset_password(session, runtime).execute(admin, user_id, body.new_password, ctx)
    return Response(status_code=204)


@users.post(
    "/{user_id}/unlock", summary="Desbloquear el inicio de sesión de un usuario", status_code=204
)
async def unlock_login(
    user_id: UUID, admin: AdminUser, session: SessionDep, runtime: RuntimeDep, ctx: ContextDep
) -> Response:
    await make_unlock_login(session, runtime).execute(admin, user_id, ctx)
    return Response(status_code=204)


@roles.get("", summary="Listar roles")
async def list_roles(_: AdminUser) -> list[RoleOut]:
    return [RoleOut(code=role, description=ROLE_DESCRIPTIONS[role]) for role in Role]


@directory.get("/dentists", summary="Listar odontólogos activos")
async def list_dentists(_: CurrentUser, session: SessionDep) -> list[DentistOut]:
    """Directorio activo de odontólogos para asignar citas a cualquier usuario autenticado."""
    listing = make_list_users(session)
    doctors: list[DentistOut] = []
    page = 1
    per_page = 100
    while True:
        users_page, total = await listing.execute(page=page, per_page=per_page, active=True)
        doctors.extend(
            DentistOut(id=user.id, full_name=user.full_name, gender=user.gender)
            for user in users_page
            if Role.ODONTOLOGO in user.roles and user.gender is not None
        )
        if page * per_page >= total:
            break
        page += 1
    return doctors


router.include_router(auth)
router.include_router(users)
router.include_router(roles)
router.include_router(directory)
