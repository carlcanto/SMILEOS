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
| `frontend/src/services/session.js` | Estado de la sesión, cliente HTTP (`api`), `login`, `logout`, renovación del token y lectura de `config.json` |
| `frontend/src/boot/session.js` | Al abrir la aplicación: lee la configuración y recupera la sesión guardada, antes de la primera navegación |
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
| **Desarrollo del frontend** | Backend en `127.0.0.1:8000` (`uv run uvicorn app.main:create_app --factory`) y, en `frontend/`, `npm install` y `npx quasar dev`; el proxy reenvía `/api` |
| **Backend en otra dirección** | `SMILEOS_API_URL=http://otro-host:8000 npx quasar dev` |

El usuario para iniciar sesión se crea con el comando `create-admin` (correo y contraseña de
al menos 10 caracteres). Ya no existe `admin`/`admin`.

## Comportamientos a tener en cuenta

- Con dos pestañas abiertas, el token de refresco se rota en cada renovación; si una pestaña usa
  un token ya rotado, el servidor lo rechaza y esa pestaña debe iniciar sesión de nuevo.
- Las páginas del dashboard que usan `localStorage` seguirán funcionando como antes; sus datos no
  se comparten entre usuarios ni dispositivos hasta que se conecten a la API.
- `config.json` se lee al cargar la aplicación; cambiarlo no requiere recompilar.

## Pantalla de administración de usuarios

**Estado:** desarrollada en la rama `cc/feat-usuarios-pantalla`. No forma parte de `cc/dev` ni de
`main` (pull request de la base a `main`: no la incluye). El motivo es que no fue elaborada por el
autor del frontend; permanece en su rama hasta que él la adopte o la reemplace
([ADR-0006](adr/0006-integracion-del-frontend-con-la-api-de-sesion.md)).

Una instalación construida desde `cc/dev` o `main` no muestra esta pantalla.

| Función | Detalle |
| --- | --- |
| Listar usuarios | Tabla con nombre, correo, roles y estado, paginada |
| Crear usuarios | Correo, nombre, contraseña inicial (10 a 128 caracteres) y uno o más roles |
| Editar | Nombre y roles; el correo no se modifica |
| Activar y desactivar | Un usuario inactivo no puede iniciar sesión; no es posible desactivar la propia cuenta ni al último administrador |
| Visibilidad | El enlace del menú y la ruta `/dashboard/usuarios` solo están disponibles para el rol `admin`; otros roles son redirigidos al dashboard |

Utiliza los endpoints existentes de `/api/v1/users` y `/api/v1/roles`; no requiere cambios en el
backend. Archivos: `frontend/src/pages/dashboard/UsersPage.vue` (nuevo), y cambios menores en
`router/routes.js`, `router/index.js` y `components/AppSidebar.vue`.

Para probarla, la imagen del frontend debe reconstruirse desde esa rama, porque el código queda
empaquetado en la imagen al construirla:

```bash
git fetch origin && git checkout cc/feat-usuarios-pantalla
cd deploy && docker compose -f docker-compose.local.yml up -d --build
```

Los datos no se pierden al reconstruir: la base de datos vive en el volumen `smileos_pgdata`.

## Pendientes

| Pendiente | Responsable |
| --- | --- |
| Confirmar dónde guardar el token de refresco (memoria o `localStorage`) | Ambos autores **[POR CONFIRMAR]** |
| Conectar cada pantalla a su módulo del backend a medida que exista (empezando por pacientes, S2) | Ambos autores |
| Integrar la pantalla de administración de usuarios a `cc/dev` y decidir su paso a `main` | Autor del backend (integración); ambos autores (adopción) |
