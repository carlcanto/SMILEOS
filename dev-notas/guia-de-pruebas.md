# Guía de pruebas de `cc/dev`

Documento acumulativo: cada sprint que entra a `cc/dev` agrega aquí qué cambió, cómo probarlo
a mano y qué resultado se espera en cada paso. Vive solo en `cc/dev` y nunca llega a `main`
(NORMAS.md). Las decisiones que siguen abiertas están en `dev-notas/decisiones-abiertas.md`.

## Antes de probar

Desde `backend/`, con un Postgres vacío:

```bash
uv sync
export DATABASE_URL=postgresql+asyncpg://smileos:smileos@127.0.0.1:5432/smileos
export JWT_SECRET=una-clave-local-de-al-menos-32-caracteres
uv run alembic upgrade head
uv run python -m app.cli create-admin --email admin@clinica.local --name "Admin"
uv run uvicorn app.main:create_app --factory --reload
```

La documentación interactiva queda en `http://127.0.0.1:8000/docs`: allí se puede pulsar
**Authorize** con el token de `POST /api/v1/auth/login` y probar cada endpoint. Con el perfil
local completo (`deploy/`), la API está detrás de nginx en `/api/v1`.

Las pruebas automáticas, con una base de pruebas aparte:

```bash
TEST_DATABASE_URL=postgresql+asyncpg://smileos:smileos@127.0.0.1:5432/smileos_test \
  uv run pytest --cov=app
```

Para los ejemplos de esta guía se usan tres usuarios creados por el administrador: uno con rol
`recepcion`, uno `odontologo` y el propio `admin`.

## Cómo preparar el pull request a `main` sin `dev-notas/`

1. Desde `cc/dev`, crear una rama para el pull request, por ejemplo `cc/release-AAAA-MM-DD`.
2. En esa rama, `git rm -r dev-notas` y un commit "chore: quitar dev-notas del pull request".
3. Abrir el pull request de esa rama a `main`.
4. Antes de traer `main` de vuelta a `cc/dev`, marcar el commit que borra `dev-notas/` como ya
   incorporado, sin aplicarlo: `git checkout cc/dev && git merge -s ours cc/release-AAAA-MM-DD`.
   Así la fusión de `main` a `cc/dev` no borra las notas.

Esta receta es una propuesta (ver `decisiones-abiertas.md`, D-01).

## Etiquetas de prueba

El commit de `cc/dev` que se prueba en una fecha queda marcado con una etiqueta
`pruebas-AAAA-MM-DD`, para que no cambie mientras se prueba aunque `cc/dev` siga avanzando:
`git fetch --tags && git checkout pruebas-AAAA-MM-DD`.
