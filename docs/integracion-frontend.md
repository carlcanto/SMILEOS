# Integración del frontend con el backend (inicio de sesión real)

Este documento describe qué se modificó en el frontend para conectarlo a la API de sesión, qué
archivos se tocaron y cómo continuar. Está dirigido a quien mantiene el frontend.
Decisión de fondo: [ADR-0006](adr/0006-integracion-del-frontend-con-la-api-de-sesion.md).

## Resumen

El inicio de sesión dejó de ser local (`admin`/`admin`) y ahora usa la API del backend. El resto
de las pantallas **no se modificó**: siguen mostrando y guardando sus datos en `localStorage`
hasta que exista su módulo en el backend.

## Archivos

### Nuevos

| Archivo | Contenido |
| --- | --- |
| `frontend/src/services/session.js` | Estado de sesión y cliente HTTP; mantiene acceso y refresco solo en memoria |
| `frontend/src/boot/session.js` | Carga la configuración de API; no restaura una sesión al abrir la aplicación |
| `frontend/public/config.json` | `{"apiBaseUrl": "/api"}`: dirección de la API |

### Modificados

| Archivo | Cambio | Motivo |
| --- | --- | --- |
| `frontend/src/pages/LoginPage.vue` | Llama a `login()` en lugar de comparar con `admin`/`admin`; el campo pasa a ser el correo; muestra el error con `Notify` en vez de `alert`; el botón se desactiva mientras verifica. **La parte visual no cambió** | El backend identifica por correo |
| `frontend/src/components/AppSidebar.vue` | `logout` invoca el cierre de sesión del servidor y borra la sesión local | Revocar el token de refresco |
| `frontend/src/router/index.js` | Guardia de navegación: `/dashboard/*` exige sesión; `/login` redirige si ya hay sesión | Proteger las pantallas |
| `frontend/quasar.config.js` | Registra el *boot* `session` y agrega el proxy de `/api` en `devServer` | Desarrollo con `quasar dev` |

No se modificó ninguna página de `src/pages/dashboard/`.

## Cómo usar la API desde una pantalla

```js
import { api } from 'src/services/session'

// GET autenticado; renueva la sesión una vez si el acceso venció
const pagina = await api('/v1/users?page=1&per_page=20')

// POST con cuerpo JSON
await api('/v1/users', { method: 'POST', body: { email, full_name, password, roles } })
```

- `api(path, { method, body })` devuelve el JSON de la respuesta, o `null` si fue 204.
- Los errores lanzan `ApiError` con `status`, `code` y `message`; el `code` es el de la API
  (por ejemplo `email_already_exists`) y es lo que conviene usar para decidir qué mostrar.
- `session.user` (reactivo) contiene el usuario y sus roles; `hasRole('admin')` los consulta.
- El contrato completo de endpoints está en `/docs` (OpenAPI) del backend y en la documentación del proyecto.

## Cómo ejecutar

| Modo | Pasos |
| --- | --- |
| **Docker (perfil local completo)** | Ver el [README](../README.md): `docker compose up`, `migrate` y `create-admin`; se abre `http://localhost` |
| **Desarrollo del frontend** | Backend en `127.0.0.1:8000` (con `uv run uvicorn app.main:create_app --factory` o con el servicio `api` de Docker Compose local) y, en `frontend/`, `npm install` y `npx quasar dev`; el proxy reenvía `/api` |
| **Backend en otra dirección** | `SMILEOS_API_URL=http://otro-host:8000 npx quasar dev` |

El usuario para iniciar sesión se crea con el comando `create-admin` (correo y contraseña de
al menos 10 caracteres). Ya no existe `admin`/`admin`.

## Comportamientos a tener en cuenta

- Los tokens de sesión solo viven en memoria. Al recargar, cerrar y volver a abrir la pestaña, o
  abrir una pestaña nueva, se debe iniciar sesión de nuevo.
- Las páginas del dashboard que usan `localStorage` seguirán funcionando como antes; sus datos no
  se comparten entre usuarios ni dispositivos hasta que se conecten a la API.
- `config.json` se lee al cargar la aplicación; cambiarlo no requiere recompilar.

## Gestión de usuarios

La ruta `/dashboard/usuarios` está disponible para el rol `admin`. Permite crear cuentas con
correo, nombre, apellido, contraseña inicial y cargo; consultar usuarios y activar o desactivar
sus accesos. Los cargos se asignan a los roles de identidad así: Administrativo → `recepcion`,
Médico → `odontologo` y Soporte → `soporte`.

Al crear o editar un usuario, se solicita su género; en las citas se usa para mostrar Dr. o Dra.
El directorio autenticado `GET /api/v1/directory/dentists` devuelve médicos activos con su nombre,
identificador y género. Las migraciones `0004` y `0005` incorporan el rol soporte y el dato de género.
## Módulos del backend disponibles para cada pantalla

Todos los módulos de la API ya existen. Las pantallas siguen usando `localStorage` hasta que se
conecten; esta tabla dice qué operaciones de `/api/v1` le corresponden a cada una. Quién puede usar
cada operación está en la [matriz de permisos](seguridad/matriz-de-permisos.md).

| Pantalla | Operaciones |
| --- | --- |
| `/dashboard/pacientes` | `GET /patients?q=&page=&per_page=` (búsqueda por nombre o cédula), `POST /patients`, `DELETE /patients/{id}` y `POST /patients/{id}/restore` (solo admin) |
| `/dashboard/pacientes/:id` | `GET` y `PATCH /patients/{id}`, `GET`/`POST .../consents`, `GET`/`PUT .../history`, `GET .../account`, `GET .../payments`, `GET`/`POST .../images` |
| `/dashboard/citas` | `GET`/`POST /agenda/appointments`, `PATCH`, `.../reschedule` y `.../status` de una cita, `GET /agenda/availability`, `GET /agenda/rooms`, `GET /directory/dentists` |
| `/dashboard/historial-clinico` | `GET`/`PUT /clinical/patients/{id}/odontogram` y `.../periodontogram` (con su `history`), `GET`/`POST /clinical/patients/{id}/documents` |
| `/dashboard/evoluciones` | `GET`/`POST /clinical/patients/{id}/evolutions`, `POST /clinical/evolutions/{id}/addenda` (una evolución no se edita; se corrige con una adenda) |
| `/dashboard/plan-tratamiento` | `GET`/`POST /clinical/patients/{id}/plans`, `PATCH /clinical/plans/{id}`, ítems en `/clinical/plans/{id}/items`, catálogo en `GET /clinical/procedures` |
| `/dashboard/inventario` | `/inventory/items` (crear, editar, archivar), `POST /inventory/items/{id}/movements`, `GET /inventory/movements`, `GET /inventory/summary` |
| `/dashboard/reportes` | `GET /reports/appointments`, `GET /reports/patients` y `GET /reports/income` (este último solo admin) |
| `/dashboard/usuarios` | Ya conectada (ver la sección anterior) |

Operaciones que todavía no tienen pantalla: pagos y recibos (`/payments`, con el encabezado
`Idempotency-Key` al registrar un pago), cierres de caja (`/cash-closures`), alertas (`/alerts`),
notificaciones (`/notifications`), bitácora de auditoría (`/audit-log`) y administración de
consultorios, horarios y procedimientos. `ClinicalDocsPage.vue` y `PeriodontogramPage.vue` existen
pero no están en `routes.js`.
Para la bitácora, las acciones, sus `entity_type` y sus `details` están en
[bitacora-acciones.md](bitacora-acciones.md).

### Respuestas de error comunes

Todas las respuestas de error tienen la forma `{"error": {"code", "message", "request_id"}}`; el
`message` ya está en español y se puede mostrar tal cual.

| Estado | `code` | Qué mostrar |
| --- | --- | --- |
| 401 | `not_authenticated`, `invalid_token` | El cliente renueva la sesión una vez; si vuelve a fallar, ir a `/login` |
| 403 | `forbidden` | La cuenta no tiene permiso; conviene ocultar la acción según `hasRole` |
| 409 | por ejemplo `cedula_already_exists`, `dentist_busy`, `room_busy`, `concurrent_conflict` | El `message`; en `concurrent_conflict`, recargar los datos y reintentar |
| 413 | `payload_too_large`, `file_too_large` | El archivo o el cuerpo es demasiado grande |
| 422 | `validation_error`, `required_field`, `invalid_period` | `validation_error` trae `details` con `loc` (el campo, por ejemplo `["body", "first_name"]`), `type` y `msg` en español, que se puede mostrar junto al campo; nunca repite el valor enviado |
| 429 | `too_many_attempts` | Esperar antes de reintentar (inicio de sesión y cambio de contraseña) |
| 503 | `database_unavailable`, `storage_unavailable` | El servicio no está disponible por el momento; reintentar más tarde |

La lista completa de códigos, con cuándo ocurre cada uno, está en
[codigos-de-error.md](codigos-de-error.md).

La cédula se guarda sin espacios y en mayúsculas, así que `pe-12-345` y `PE-12-345` son el mismo
paciente; los nombres de consultorios y los códigos de procedimientos tampoco distinguen mayúsculas.

## Pendientes

| Pendiente | Responsable |
| --- | --- |
| Conectar cada pantalla a su módulo del backend (ver la tabla de módulos por pantalla) | Ambos autores |
