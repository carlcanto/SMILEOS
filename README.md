# SmileOS

Sistema de gestión para la Clínica Odontológica del Centro Regional Universitario de
Veraguas (CRUV). Proyecto de tesis de la Escuela de Ingeniería en Informática,
Universidad de Panamá.

Monolito modular con arquitectura hexagonal. El mismo código corre en dos perfiles:
**local** (una computadora dentro de la clínica) y **nube** (presentación de la tesis).

## Estructura

| Carpeta | Contenido |
| --- | --- |
| `frontend/` | Web (Vue 3 + Quasar) |
| `backend/` | API y worker (FastAPI, SQLAlchemy, Alembic) |
| `deploy/` | Docker Compose, nginx y ejemplos de variables de entorno |
| `docs/` | Decisiones de arquitectura (`adr/`), bitácora por sprint (`sprints/`) y material de campo (`campo/`) |

## Arranque rápido (perfil local, con Docker)

```bash
cd deploy
cp env/.env.local.example .env        # y cambiar POSTGRES_PASSWORD y JWT_SECRET (openssl rand -hex 32)
docker compose -f docker-compose.local.yml up -d --build
docker compose -f docker-compose.local.yml run --rm api alembic upgrade head
docker compose -f docker-compose.local.yml run --rm api python -m app.cli create-admin --email admin@clinica.local --name "Nombre Apellido"
```

El último comando pide la contraseña del primer administrador (mínimo 10 caracteres).

Abrir `http://localhost` (o el `HTTP_PORT` elegido) e iniciar sesión con el administrador creado.
Comprobar la salud con `http://localhost/api/health/ready`.

Verificación automática del despliegue (salud, inicio de sesión, renovación y cierre; requiere
`bash` y `curl`):

```bash
VERIFY_EMAIL=admin@clinica.local VERIFY_PASSWORD='...' deploy/verify.sh http://localhost
```

El mismo script verifica la nube, apuntando a la dirección de la API de Render.

## Nube (presentación de la tesis)

Supabase + Render + Vercel, solo con datos ficticios. El backend crea las tablas y el
administrador inicial en cualquier proyecto de Supabase vacío: basta apuntar `DATABASE_URL` a él.
Guía paso a paso: [docs/despliegue-nube.md](docs/despliegue-nube.md).

## Desarrollo del backend (sin Docker)

Requiere Python 3.13, [uv](https://docs.astral.sh/uv/) y un Postgres.

```bash
cd backend
cp .env.example .env
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:create_app --factory --reload
```

Pruebas y calidad (`TEST_DATABASE_URL` apunta a una base de pruebas):

```bash
uv run ruff check . && uv run ruff format --check .
uv run mypy app tests
TEST_DATABASE_URL=postgresql+asyncpg://smileos:smileos@127.0.0.1:5432/smileos_test uv run pytest --cov=app
```

## Desarrollo del frontend

```bash
cd frontend
npm install
npx quasar dev
```

El inicio de sesión usa la API del backend (correo y contraseña del usuario creado con
`create-admin`). Con `quasar dev`, las peticiones a `/api` se reenvían a `127.0.0.1:8000`
(`SMILEOS_API_URL` lo cambia). Detalle en [docs/integracion-frontend.md](docs/integracion-frontend.md).

## Documentación

- [ADR-0001 Monolito modular hexagonal](docs/adr/0001-monolito-modular-hexagonal.md)
- [ADR-0002 Perfiles local y nube](docs/adr/0002-perfiles-local-y-nube.md)
- [ADR-0003 Cola en Postgres, sin Redis](docs/adr/0003-postgres-como-cola-sin-redis.md)
- [ADR-0004 Autenticación propia](docs/adr/0004-autenticacion-propia-jwt-y-refresh-rotativo.md)
- [ADR-0005 Esquema y administrador inicial en cualquier Supabase](docs/adr/0005-esquema-y-administrador-inicial-en-cualquier-supabase.md)
- [ADR-0006 Integración del frontend con la API de sesión](docs/adr/0006-integracion-del-frontend-con-la-api-de-sesion.md)
- [Integración del frontend con el backend](docs/integracion-frontend.md)
- [Despliegue en la nube](docs/despliegue-nube.md)
- Bitácora: [S0](docs/sprints/S0.md), [S1](docs/sprints/S1.md) y [S1b](docs/sprints/S1b.md)

## Ramas

`main` es la rama estable; `cc/dev` es la base de integración del backend y de ella salen
las ramas de cada función.
