# SmileOS

Sistema de gestión para la Clínica Odontológica del CRUV (Universidad de Panamá). Es el
proyecto de tesis de dos autores: el backend y la base de datos (Carlos Canto) y el
frontend (Virgilio Díaz de León). Monolito modular con arquitectura hexagonal; el mismo
código corre en dos perfiles: **local** (una computadora en la clínica) y **nube**
(presentación de la tesis: Vercel, Render y Supabase, solo con datos ficticios).

Contexto completo: `README.md`, `docs/adr/` (decisiones), `docs/sprints/` (bitácora por
sprint) y el documento de la tesis:
https://claude.ai/artifact/FfctBmqCTqHycG4eZzWmPc

## Reglas de trabajo (obligatorias)

- **Commits**: autor y firmante son `Carlos Canto <carloscanto04@gmail.com>`. Sin trailers
  `Co-Authored-By` ni `Claude-Session`, sin mencionar a Claude ni ninguna firma en commits,
  descripciones de pull request o código.
- **Ramas**: `main` es la estable; solo recibe cambios por pull request desde `cc/dev`, con
  el autor del frontend informado. Se trabaja en `cc/dev`; cada función sale de ella en una
  rama `cc/feat-<módulo>`; la rama se sube al repositorio (evidencia y trazabilidad) y vuelve a
  `cc/dev` con una fusión `--no-ff` cuando el sprint está completo y todas las verificaciones
  pasan. `cc/dev` es la rama de integración: ahí se hacen las pruebas manuales antes del pull
  request a `main`. Una pantalla que no elaboró el autor del
  frontend se mantiene en su rama `cc/feat-*` y no se promueve a `main` hasta que él la adopte
  (ADR-0006). Los cambios que lleguen a `main` se incorporan de vuelta a `cc/dev` con una fusión.
- **Antes de cada commit**, desde `backend/`: `uv run ruff check .`,
  `uv run ruff format --check .`, `uv run mypy app tests` y `uv run pytest`
  (cobertura mínima 80 %). Desde `frontend/`: `npm run lint`.
- **Documentación**: una decisión de arquitectura nueva lleva un ADR en `docs/adr/`.
  `docs/sprints/` registra **solo lo que ya entró a `main`**, porque es lo probado: la entrada
  de un sprint, con los siete puntos de la plantilla (objetivo, decisiones, cambios, pruebas,
  problemas y soluciones, evidencia, pendientes), se escribe cuando su pull request a `main` se
  fusiona, y entonces se refleja en el documento de la tesis. Las entradas S0, S1 y S1b se
  escribieron antes de esta regla.
- **Notas de desarrollo (`dev-notas/`)**: viven solo en `cc/dev` y nunca llegan a `main`; el
  pull request de `cc/dev` a `main` las excluye (la receta está al inicio de
  `dev-notas/guia-de-pruebas.md`). Son dos documentos acumulativos:
  `dev-notas/guia-de-pruebas.md` (por sprint: qué cambió, cómo probarlo y qué se espera) y
  `dev-notas/decisiones-abiertas.md` (cada **[POR CONFIRMAR]**: qué falta decidir, quién
  decide, el valor provisional y dónde está el detalle).
- **No inventar**: lo que no está confirmado se marca **[POR CONFIRMAR]**. No citar
  fuentes bibliográficas que no se hayan verificado.
- **Redacción de la tesis**: forma impersonal.

## Estructura

| Carpeta | Contenido |
| --- | --- |
| `backend/` | API y worker (FastAPI, SQLAlchemy 2 asíncrono, asyncpg, Alembic, `uv`, Python 3.13) |
| `frontend/` | Web (Vue 3 + Quasar). Es trabajo del otro autor: no refactorizar sin acordarlo |
| `deploy/` | Docker Compose del perfil local, nginx y ejemplos de variables de entorno |
| `docs/` | `adr/`, `sprints/`, `campo/` (material de la clínica) |

Cuatro procesos (`frontend`, `api`, `worker`, `db`) a partir de tres imágenes; `api` y
`worker` usan la misma imagen con comandos distintos.

## Comandos

```bash
# Backend (desde backend/)
uv sync
uv run uvicorn app.main:create_app --factory --reload
uv run alembic upgrade head
TEST_DATABASE_URL=postgresql+asyncpg://smileos:smileos@127.0.0.1:5432/smileos_test uv run pytest --cov=app

# Perfil local completo (desde deploy/, con deploy/.env creado a partir de env/.env.local.example)
docker compose -f docker-compose.local.yml up -d --build
docker compose -f docker-compose.local.yml run --rm api alembic upgrade head
docker compose -f docker-compose.local.yml run --rm api python -m app.cli create-admin --email ... --name ...
```

## Convenciones del backend

- Cada módulo de `backend/app/modules/<módulo>/` tiene cuatro capas: `domain` (reglas, sin
  FastAPI ni SQL), `application` (casos de uso y puertos), `infrastructure` (adaptadores) y
  `api` (routers y esquemas). Un módulo usa a otro solo a través de su capa `application`.
- Lo que cambia entre perfiles va detrás de puertos con un adaptador por perfil
  (`FileStorage`, `NotificationChannel`). El código no tiene ramas por perfil: todo sale de
  variables de entorno (`app/shared/config.py`).
- Supabase se usa solo como Postgres y almacenamiento. No usar Supabase Auth ni RLS: no
  existen en el perfil local. SQL estándar de Postgres.
- Reglas que no pueden fallar se imponen en la base de datos (restricciones, secuencias,
  llaves únicas), no solo en el código. Un caso de uso decide cuándo hacer `commit`; los
  ayudantes no lo hacen por su cuenta.
- La cola de notificaciones es la tabla `notification_outbox` (sin Redis ni Celery),
  escrita en la misma transacción que la acción que la origina.
- Un único formato de error: `{"error": {"code", "message", "request_id"}}`. Los errores 422
  indican dónde falló, nunca el valor recibido.
- **Privacidad**: nada de datos clínicos ni personales en logs, mensajes de error ni
  parámetros de consulta registrados. Las pruebas y la nube usan datos ficticios.
- Las migraciones se aplican con comando explícito por defecto (`alembic upgrade head` o
  `python -m app.cli migrate`); solo en la nube se activa `RUN_MIGRATIONS_ON_START=true`, con
  un candado de la base. Cada migración que crea una tabla debe activar RLS
  (`ALTER TABLE ... ENABLE ROW LEVEL SECURITY`, sin políticas): una prueba lo exige.
- La base de datos puede ser cualquier Postgres vacío (contenedor local o un proyecto de
  Supabase de cualquier cuenta); `DATABASE_URL` se acepta como la entrega Supabase. En la
  nube se usa solo el *Session pooler* (puerto 5432).
- Autenticación: los roles y el estado activo se leen de la base en cada petición; los
  endpoints se protegen con `require_roles(...)` (`modules/identity/api/dependencies.py`).
  Toda acción de escritura relevante registra un evento en `audit_log` dentro de la misma
  transacción, sin contraseñas, tokens ni datos clínicos.

## Estado

S0 (fundaciones), la preparación del despliegue en la nube (`docs/despliegue-nube.md`), S1
(identidad: login con JWT y refresco rotativo, Argon2id, roles `admin`, `odontologo` y
`recepcion`, gestión de usuarios, auditoría de solo inserción) y S1b (el frontend inicia sesión
contra la API; `deploy/verify.sh`) están completos. El perfil local funciona de punta a punta con
inicio de sesión real; las pantallas del frontend sin módulo en el backend siguen usando datos
locales del navegador. Siguiente: promover la base a `main`, ejecutar el despliegue en la nube y
S2 (pacientes), el primer módulo clínico, que sirve de plantilla para los demás. Pendientes
abiertos: confirmar con el autor del frontend dónde guardar el token de refresco y el enum de
estados de cita, restablecimiento de contraseña, ejecutar el despliegue en la nube con las
cuentas del autor (Supabase, Render y Vercel) y la lista de **[POR CONFIRMAR]** del documento
de la tesis.
