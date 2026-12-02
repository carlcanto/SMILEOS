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
## Pendientes

| Pendiente | Responsable |
| --- | --- |
| Conectar cada pantalla a su módulo del backend a medida que exista (empezando por pacientes, S2) | Ambos autores |
