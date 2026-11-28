# ADR-0006 — Integración del frontend con la API de sesión y promoción a `main`

- Estado: aceptada (2026-11-28); el almacenamiento de los tokens queda **[POR CONFIRMAR]** con el autor del frontend
- Complementa: [ADR-0004](0004-autenticacion-propia-jwt-y-refresh-rotativo.md) y [ADR-0002](0002-perfiles-local-y-nube.md)

## Contexto

El backend expone desde S1 la API de sesión (login, refresco rotativo, cierre de sesión). El
frontend, hasta este punto, aceptaba el usuario `admin`/`admin` sin comunicarse con el servidor
y guardaba los datos de cada pantalla en `localStorage`. Se requería que el perfil local
funcionara de punta a punta con un inicio de sesión real, sin alterar las pantallas ya
construidas por el autor del frontend, y que `main` pudiera recibir esa base.

## Decisiones

| Decisión | Motivo |
| --- | --- |
| El token de acceso (15 min) se mantiene **solo en memoria**; el token de refresco (7 días) se guarda en `localStorage` | Un script malicioso (XSS) no encuentra el token de acceso en el almacenamiento; el refresco permite conservar la sesión al recargar. Tiene un compromiso conocido: un XSS podría leer el refresco |
| Las renovaciones se **serializan** (una sola en curso) | Dos renovaciones simultáneas con el mismo token activan la detección de reuso del backend y cierran todas las sesiones |
| Ante un 401 se renueva la sesión **una vez** y se reintenta la petición | Evita errores por vencimiento del acceso sin intervención de la persona |
| Sin dependencias nuevas: cliente HTTP con `fetch` | Menos superficie y nada que actualizar; el cliente ocupa unas 150 líneas |
| La URL de la API se lee de `/config.json` en tiempo de ejecución; por defecto `/api` | Un mismo build sirve en local (nginx, mismo origen) y en la nube (otra URL) sin recompilar |
| `quasar dev` reenvía `/api` a `http://127.0.0.1:8000` (variable `SMILEOS_API_URL`) | En desarrollo no se necesita CORS ni nginx |
| El router exige sesión para `/dashboard/*` y redirige `/login` si ya existe | Las pantallas dejan de ser accesibles sin iniciar sesión |
| Las pantallas que aún no tienen backend conservan sus datos en `localStorage` | Se evita bloquear al autor del frontend; se conectan módulo por módulo |
| `deploy/verify.sh` verifica salud, sesión y renovación en cualquier dirección | Convierte "funciona en local y en la nube" en una comprobación repetible |

### Ramas y promoción a `main`

- `main` contiene la **estructura base** (`backend/`, `frontend/`, `deploy/`, `docs/`) y las pantallas
  elaboradas por el autor del frontend. Se actualiza mediante *pull request* desde `cc/dev`.
- Una pantalla que **no** elaboró el autor del frontend (por ejemplo, la administración de
  usuarios) se desarrolla en una rama `cc/feat-*`, se integra a `cc/dev` y **no** se promueve a
  `main` hasta que el autor del frontend la adopte o la reemplace.
- Los cambios del autor del frontend que lleguen a `main` se incorporan de vuelta a `cc/dev`
  con una fusión, y se ubican bajo `frontend/`.

## Consecuencias

- Con dos pestañas abiertas, cada renovación rota el token guardado; la pestaña que use un token
  ya rotado recibe un rechazo y debe iniciar sesión de nuevo.
- Si el frontend se sirve desde otro origen (nube), `config.json` debe apuntar a la API y el
  backend debe permitir ese origen en `CORS_ORIGINS`.
- Dónde guardar el token de refresco (memoria o `localStorage`) se decide de forma definitiva
  con el autor del frontend **[POR CONFIRMAR]**.
- El inicio de sesión usa el **correo** como identificador, no un nombre de usuario.
