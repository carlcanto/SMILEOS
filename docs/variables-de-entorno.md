# Variables de entorno del backend

El backend se configura solo con variables de entorno (`backend/app/shared/config.py`). El mismo
código corre en la clínica (perfil `local`, con `deploy/docker-compose.local.yml`) y en la nube
(perfil `cloud`, en Render); lo único que cambia son estos valores.

Cómo leer las columnas:

- **Por defecto**: el valor que se usa si la variable no está definida. "obligatoria" quiere
  decir que la API no arranca sin ella.
- **Local**: `deploy/.env` si se cambia en ese archivo (el compose la pasa a la API y al
  worker); "fija" si el compose le da un valor que no se cambia desde `deploy/.env`; "no se
  pasa" si el compose no la entrega, y entonces vale lo de la columna "Por defecto".
- **Nube**: "sí" si aparece, con su explicación, en `deploy/env/.env.cloud.example`; "no" si no
  aparece y se queda con el valor por defecto (se puede agregar igual en Render).

Los valores marcados [POR CONFIRMAR] son razonables pero aún no los decidió el equipo.

Una prueba (`backend/tests/test_env_catalog.py`) falla si una variable nueva no está en esta
tabla, si la tabla nombra una que ya no existe, o si cambia un valor por defecto o lo que dicen
las columnas Local y Nube sin actualizar este documento.

## Base de datos y perfil

| Variable | Por defecto | Qué hace | Local | Nube |
|---|---|---|---|---|
| `APP_PROFILE` | `local` | Perfil de la instalación: `local` (clínica) o `cloud` (presentación) | fija | sí |
| `DATABASE_URL` | obligatoria | Cadena de conexión a Postgres. Acepta `postgresql://` y `postgres://` tal como los da Supabase, y pide cifrado con hosts de Supabase. Rechaza el *Transaction pooler* (puerto 6543). En local se arma con `POSTGRES_USER`, `POSTGRES_PASSWORD` y `POSTGRES_DB` | deploy/.env | sí |
| `DATABASE_CONNECT_TIMEOUT_SECONDS` | `10` | Cuánto esperar para conectarse a la base antes de responder 503 `database_unavailable` [POR CONFIRMAR] | no se pasa | sí |
| `DATABASE_COMMAND_TIMEOUT_SECONDS` | `30` | Cuánto puede tardar una consulta antes de cortarse [POR CONFIRMAR] | no se pasa | sí |
| `RUN_MIGRATIONS_ON_START` | `false` | Aplica las migraciones al arrancar la API. Pensado para la nube, donde no hay terminal para correr `alembic` | no se pasa | sí |

## Acceso y seguridad

| Variable | Por defecto | Qué hace | Local | Nube |
|---|---|---|---|---|
| `JWT_SECRET` | obligatoria | Firma de las sesiones. Mínimo 32 caracteres y distinta en cada instalación | deploy/.env | sí |
| `ACCESS_TOKEN_MINUTES` | `15` | Minutos que dura el token de acceso | deploy/.env | no |
| `REFRESH_TOKEN_DAYS` | `7` | Días que dura la sesión sin volver a escribir la contraseña | deploy/.env | no |
| `LOGIN_MAX_FAILURES` | `5` | Intentos fallidos que bloquean una cuenta [POR CONFIRMAR] | deploy/.env | sí |
| `LOGIN_IP_MAX_FAILURES` | `30` | Intentos fallidos que bloquean una IP. Más alto que el de una cuenta porque en la clínica todos comparten la red [POR CONFIRMAR] | deploy/.env | sí |
| `LOGIN_WINDOW_MINUTES` | `15` | Ventana en la que se cuentan esos intentos [POR CONFIRMAR] | deploy/.env | sí |
| `LOGIN_LOCKOUT_MINUTES` | `15` | Minutos que dura el bloqueo [POR CONFIRMAR] | deploy/.env | sí |
| `TRUSTED_PROXIES` | (vacío) | Proxies cuyas cabeceras `X-Forwarded-For` y `X-Forwarded-Proto` se creen, separados por comas. En local el compose pone la red de Docker (nginx); en Render, `*` | deploy/.env | sí |
| `CORS_ORIGINS` | (vacío) | Orígenes del navegador que pueden llamar a la API, separados por comas. Solo hace falta en la nube, donde la web (Vercel) y la API (Render) tienen orígenes distintos | no se pasa | sí |
| `API_DOCS` | `true` | Publica `/docs` y `/openapi.json` [POR CONFIRMAR] | deploy/.env | sí |
| `AUDIT_READS` | `false` | Registra en la bitácora cada lectura de la ficha clínica (quién vio qué paciente) [POR CONFIRMAR] | deploy/.env | sí |
| `BOOTSTRAP_ADMIN_EMAIL` | (vacío) | Correo del primer administrador, que se crea al arrancar si la base no tiene usuarios. Las tres `BOOTSTRAP_ADMIN_*` van juntas o ninguna; conviene borrarlas después de entrar | no se pasa | sí |
| `BOOTSTRAP_ADMIN_NAME` | (vacío) | Nombre de ese administrador | no se pasa | sí |
| `BOOTSTRAP_ADMIN_PASSWORD` | (vacío) | Contraseña de ese administrador | no se pasa | sí |

En local el primer administrador se crea con `python -m app.cli create-admin`, como dice el
encabezado de `deploy/docker-compose.local.yml`.

## Imágenes y archivos

| Variable | Por defecto | Qué hace | Local | Nube |
|---|---|---|---|---|
| `STORAGE_BACKEND` | `local` | Dónde se guardan las imágenes: `local` (disco) o `supabase` (Supabase Storage) | fija | sí |
| `STORAGE_LOCAL_PATH` | `/srv/uploads` | Carpeta de las imágenes con `STORAGE_BACKEND=local` (un volumen de Docker) | fija | no |
| `SUPABASE_URL` | (vacío) | URL del proyecto de Supabase, con `STORAGE_BACKEND=supabase` | no se pasa | sí |
| `SUPABASE_SERVICE_ROLE_KEY` | (vacío) | Clave de servicio de Supabase. Solo vive en el servidor; nunca llega al navegador | no se pasa | sí |
| `STORAGE_BUCKET` | `smileos-images` | Bucket de Supabase Storage donde van las imágenes | no se pasa | sí |
| `MAX_UPLOAD_MB` | `20` | Tamaño máximo de un archivo subido, en MB | deploy/.env | sí |

## Recordatorios y correo

| Variable | Por defecto | Qué hace | Local | Nube |
|---|---|---|---|---|
| `WORKER_POLL_SECONDS` | `30` | Cada cuántos segundos el worker revisa la cola de recordatorios cuando no hay trabajo | deploy/.env | sí |
| `WORKER_IN_API` | `false` | Procesa la cola dentro de la propia API, para la nube sin proceso worker aparte (Render Free) [POR CONFIRMAR] | no se pasa | sí |
| `WORKER_BATCH_SIZE` | `50` | Cuántos mensajes toma el worker en cada vuelta | no se pasa | no |
| `NOTIFICATION_MAX_ATTEMPTS` | `20` | Intentos de envío de un recordatorio antes de darlo por fallido | deploy/.env | no |
| `NOTIFICATION_RETRY_BASE_SECONDS` | `30` | Espera antes del primer reintento; se duplica en cada intento | no se pasa | no |
| `NOTIFICATION_RETRY_MAX_SECONDS` | `1800` | Espera máxima entre reintentos | no se pasa | no |
| `SMTP_HOST` | (vacío) | Servidor de correo. Sin `SMTP_HOST` y `SMTP_FROM` el correo queda apagado y los recordatorios salen solo como alerta en pantalla | deploy/.env | sí |
| `SMTP_PORT` | `587` | Puerto del servidor de correo: 587 con STARTTLS o 465 con `SMTP_SSL=true` | deploy/.env | sí |
| `SMTP_USERNAME` | (vacío) | Usuario del servidor de correo | deploy/.env | sí |
| `SMTP_PASSWORD` | (vacío) | Contraseña del servidor de correo | deploy/.env | sí |
| `SMTP_FROM` | (vacío) | Dirección que firma los correos | deploy/.env | sí |
| `SMTP_STARTTLS` | `true` | Usa STARTTLS (puerto 587) | deploy/.env | sí |
| `SMTP_SSL` | `false` | Usa conexión cifrada desde el inicio (puerto 465) | deploy/.env | sí |
| `SMTP_TIMEOUT_SECONDS` | `15` | Cuánto esperar al servidor de correo antes de dar el intento por fallido | no se pasa | no |

## Clínica

| Variable | Por defecto | Qué hace | Local | Nube |
|---|---|---|---|---|
| `CLINIC_TIMEZONE` | `America/Panama` | Zona horaria de la clínica: define qué es "un día" en la agenda, la caja y los reportes | deploy/.env | sí |
| `CLINIC_NAME` | `Clínica dental` | Nombre en el encabezado de los comprobantes de pago [POR CONFIRMAR] | deploy/.env | sí |
| `CLINIC_TAX_ID` | (vacío) | RUC en los comprobantes | deploy/.env | sí |
| `CLINIC_ADDRESS` | (vacío) | Dirección en los comprobantes | deploy/.env | sí |
| `CLINIC_PHONE` | (vacío) | Teléfono en los comprobantes | deploy/.env | sí |

## Otras

| Variable | Por defecto | Qué hace | Local | Nube |
|---|---|---|---|---|
| `LOG_LEVEL` | `INFO` | Nivel de los registros de la API y del worker | deploy/.env | sí |
| `FEATURE_PATIENT_PORTAL` | `false` | Interruptor del portal de pacientes, que el frontend consulta en `GET /api/v1/config/public` | no se pasa | no |
