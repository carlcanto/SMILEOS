# S1b — Perfil local de punta a punta (bitácora)

Fecha: 2026-11-28 · Rama: `cc/dev` · Estado: **completo en local**; falta promover a `main` y
ejecutar el despliegue en la nube.

## 1. Objetivo

Que el perfil local funcione completo, con inicio de sesión real desde la web, conservando las
pantallas del autor del frontend, y dejar una verificación repetible del despliegue.

## 2. Decisiones

Detalle y alternativas en el [ADR-0006](../adr/0006-integracion-del-frontend-con-la-api-de-sesion.md).

| Decisión | Motivo |
| --- | --- |
| Token de acceso en memoria; token de refresco en `localStorage` | Equilibrio entre conservar la sesión y reducir la exposición ante XSS (**[POR CONFIRMAR]** con el autor del frontend) |
| Renovaciones serializadas y un reintento ante 401 | Evitar que la detección de reuso cierre las sesiones |
| URL de la API en `config.json` (por defecto `/api`) | Un mismo build para local y nube |
| Pantallas sin backend conservan sus datos locales | No bloquear el avance del frontend |
| `deploy/verify.sh` | Verificación repetible de local y nube |
| La pantalla de usuarios va en una rama aparte y no se promueve a `main` | `main` solo recibe lo elaborado o adoptado por el autor del frontend |

## 3. Cambios

- Frontend: `services/session.js`, `boot/session.js`, `public/config.json`; cambios en
  `LoginPage.vue`, `AppSidebar.vue`, `router/index.js` y `quasar.config.js` (detalle en
  [integracion-frontend.md](../integracion-frontend.md)).
- Despliegue: `deploy/verify.sh`.
- Fusión de `main` (VERSION 3.0 del autor del frontend) en `cc/dev`.
- Documentación: ADR-0006, `docs/integracion-frontend.md`, README y `NORMAS.md`.

## 4. Pruebas

| Prueba | Resultado |
| --- | --- |
| `npm run lint` y `npm run build` | Sin errores |
| Compose local completo (`db`, `api`, `worker`, `frontend`) | Los cuatro procesos quedan sanos |
| Recorrido en navegador (Chromium) contra `http://localhost:8080` | Ruta protegida redirige al login; contraseña incorrecta se rechaza; el login correcto entra; el token de refresco se guarda y se rota al recargar; el de acceso no se guarda; las pantallas existentes se muestran; el cierre de sesión borra el token y vuelve a proteger; sin errores de JavaScript |
| `deploy/verify.sh --full` contra nginx y contra la API directa | Salud, rutas públicas, inicio de sesión, renovación, reuso del refresco y cierre de sesión correctos |

## 5. Problemas encontrados y cómo se resolvieron

| Problema | Causa | Solución |
| --- | --- | --- |
| Los conflictos de la fusión con `main` | `main` conserva el frontend en la raíz; `cc/dev` lo tiene en `frontend/` | Git reubicó los archivos modificados; 3 conflictos de ubicación se resolvieron a mano (dos páginas nuevas conservadas y una eliminada) |
| `verify.sh` daba falla de salud detrás de nginx | nginx responde la web a `/health` (ruta desconocida) con código 200 | El script examina el contenido de la respuesta, no solo el código |
| La construcción de las imágenes no alcanzaba internet en el entorno de pruebas | El entorno solo permite salida por un proxy | Se construyó desde una copia con la CA del proxy; los Dockerfile del repositorio no cambian |

## 6. Evidencia

Commits de la fusión y de S1b en `cc/dev` (ver `git log`) y salida de `deploy/verify.sh --full`.

## 7. Pendientes

| Pendiente | Quién |
| --- | --- |
| Promover la base a `main` mediante pull request, informando al autor del frontend | Autor del backend |
| Integrar a `cc/dev` la pantalla mínima de administración de usuarios (rama `cc/feat-usuarios-pantalla`, descrita en [integracion-frontend.md](../integracion-frontend.md)) | Autor del backend |
| Confirmar dónde guardar el token de refresco | Ambos autores |
| Ejecutar el despliegue en la nube y verificarlo con `deploy/verify.sh` | Autor del backend |
| Conectar cada pantalla a su módulo conforme exista (S2: pacientes) | Ambos autores |
