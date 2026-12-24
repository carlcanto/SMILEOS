# SmileOS frente al OWASP Top 10 (2021)

Revisión de endurecimiento del sprint S9. Para cada riesgo del
[OWASP Top 10 2021](https://owasp.org/Top10/) se indica qué protege hoy el backend, dónde está
en el código o la configuración, cómo se comprueba y qué queda pendiente. "Pendiente" no es
un hallazgo oculto: es trabajo decidido para después o que depende de la clínica.

Estado de los hallazgos: **el backend no tiene hallazgos altos abiertos** en lo que se
revisó. Hay uno alto en el frontend: sus dependencias tienen vulnerabilidades conocidas
(D-57), que corrige Virgilio subiendo versiones. Los demás puntos están en la última sección. El análisis con OWASP ZAP (`deploy/zap-baseline.sh`)
queda por correr contra una instalación con Docker [POR CONFIRMAR, D-55].

El análisis estático del código del backend con `bandit` corre en cada CI (job `dependencias`)
y lo detiene ante un hallazgo de severidad media o alta. Al 12-dic no hay ninguno; los 20 de
severidad baja se revisaron a mano: son `assert` de invariantes internas (no protegen nada) y
constantes como `ACCESS_TOKEN_TYPE = "access"` que la herramienta toma por contraseñas.

## A01 — Control de acceso roto

| Protección | Dónde | Prueba |
| --- | --- | --- |
| Cada endpoint exige sesión y rol (`AdminUser`, `ClinicalStaff`, `DentistOrAdmin`, `require_roles`) | `identity/api/dependencies.py`; `docs/seguridad/matriz-de-permisos.md` | Pruebas de permisos en cada módulo; `test_route_permissions.py` recorre todas las rutas sin sesión y con cada rol |
| El usuario se lee de la base en cada petición: desactivar o cambiar roles tiene efecto inmediato | `AuthenticateAccessToken` | `test_identity_auth.py` |
| Siempre queda un administrador activo (filas bloqueadas con `FOR UPDATE`) | `_ensure_not_last_admin` | `test_identity_users.py` |
| RLS activado en todas las tablas: la API REST de Supabase no expone datos aunque se use su llave pública | migraciones | `test_migrations.py` (falla si una tabla nueva no activa RLS) |
| CORS cerrado: solo los orígenes de `CORS_ORIGINS` | `main.py` | `test_cors.py` |

Pendiente: permisos por registro ("cada odontóloga ve solo a sus pacientes") no existen;
todo el personal clínico ve todas las fichas [POR CONFIRMAR, D-02].

## A02 — Fallas criptográficas

| Protección | Dónde |
| --- | --- |
| Contraseñas con Argon2id (memory-hard), nunca en texto | `Argon2PasswordHasher` |
| Tokens de refresco aleatorios de 256 bits; en la base solo su SHA-256 | `SecureTokenGenerator` |
| JWT firmado con `JWT_SECRET` de al menos 32 caracteres (la API no arranca con uno corto) | `config.py` |
| Conexión a Supabase con `ssl=require` | `normalize_database_url` |
| HSTS cuando la petición llega por HTTPS (Render) | `security_headers.py` |
| Llaves del límite de intentos como HMAC: la tabla no guarda correos ni IPs | `SqlLoginThrottle` |

Pendiente: en la red de la clínica el tráfico va por HTTP (nginx en el puerto 80)
[POR CONFIRMAR, D-54]. Los respaldos no van cifrados; la carpeta se crea con permisos solo
para el dueño (`umask 077`) [POR CONFIRMAR, D-51].

## A03 — Inyección

| Protección | Dónde |
| --- | --- |
| Todo el SQL pasa por SQLAlchemy con parámetros; no hay SQL armado con texto del usuario | repositorios de cada módulo |
| Los filtros de texto (`action`, `entity_type`) se validan con un patrón `^[a-z0-9_]+$` | `audit/api/router.py` |
| Validación de entrada con Pydantic: tipos, largos máximos y formatos | `api/schemas.py` de cada módulo |
| Los PDF de comprobantes se generan con fpdf2 a partir de datos, sin HTML del usuario | `finance` |

## A04 — Diseño inseguro

- Arquitectura hexagonal: las reglas viven en casos de uso probados sin HTTP (ADR-0001).
- Reglas críticas en la base, no solo en el código: exclusión de citas solapadas, bitácora y
  movimientos de inventario de solo inserción (disparadores), notas clínicas firmadas que no
  se editan (ADR-0008, 0009, 0013).
- Cobros idempotentes con `Idempotency-Key` (ADR-0011).
- Tamaño máximo de cada petición en la propia API (1 MB en JSON, `MAX_UPLOAD_MB` más 1 MB
  en subidas): sin él, en la nube, donde no hay nginx, una sola petición grande sin sesión
  agotaba la memoria del servicio. Responde 413 `payload_too_large`.

## A05 — Configuración de seguridad incorrecta

| Protección | Dónde | Prueba |
| --- | --- | --- |
| Cabeceras en la API: `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, CSP `default-src 'none'` en JSON y `Cache-Control: no-store` en `/api/` | `shared/security_headers.py` | `test_hardening.py` |
| Cabeceras en nginx para la web y `server_tokens off` | `deploy/nginx/default.conf` | `nginx -t` |
| Errores con un formato único, sin trazas ni valores enviados | `shared/errors.py` | `test_errors.py` |
| Contenedores con usuario sin privilegios; base y API sin puertos publicados al exterior | `Dockerfile`, `docker-compose.local.yml` | — |
| `/docs` se puede apagar con `API_DOCS=false` | `main.py` | `test_hardening.py` |

Pendiente: `/docs` sigue encendido en la nube porque el frontend lo usa como contrato
[POR CONFIRMAR, D-53]. La web (Vercel o nginx) no tiene CSP propia: depende de cómo el
frontend carga sus scripts y el odontograma [POR CONFIRMAR, D-56].

## A06 — Componentes vulnerables y desactualizados

- Dependencias fijadas en `uv.lock` y `package-lock.json`; CI instala con `--frozen` / `npm ci`.
- Imágenes base oficiales (`python:3.13-slim`, `postgres:16-alpine`, `nginx:1.27-alpine`).

- Job `dependencias` en CI: `pip-audit` sobre las dependencias del backend, bloqueante
  (al 12-dic sin hallazgos); `npm audit` del frontend, solo informativo.

Pendiente: el frontend tiene 6 vulnerabilidades conocidas en sus dependencias (1 crítica en
`quasar`, 5 altas). Se corrigen subiendo versiones; la decisión es de Virgilio
[POR CONFIRMAR, D-57].

## A07 — Fallas de identificación y autenticación

| Protección | Dónde | Prueba |
| --- | --- | --- |
| **Límite de intentos (S9)**: 5 fallos en 15 minutos bloquean la cuenta 15 minutos; 30 fallos desde una IP la bloquean. Responde 429 con `Retry-After`, igual exista o no el correo | `Login`, `SqlLoginThrottle` | `test_hardening.py` |
| Límite también en nginx: 10 intentos por minuto por IP en `/api/v1/auth/login` | `deploy/nginx/default.conf` | prueba manual (guía S9) |
| Misma respuesta y mismo tiempo para correo inexistente o contraseña mala (hash falso) | `Login` | `test_identity_auth.py` |
| Política de contraseñas (al menos 10 caracteres y distinta del correo) | `password_policy.py` | `test_password_policy.py` |
| Acceso de 15 minutos; refresco rotativo de 7 días con detección de reuso. La revocación es atómica: dos peticiones simultáneas con el mismo token no abren dos sesiones (la segunda cuenta como reuso) | ADR-0004, `SqlRefreshTokenRepository.revoke` | `test_identity_auth.py` |
| Cambiar la contraseña o desactivar cierra las demás sesiones | `ChangePassword`, `SetUserActive` | — |
| Cambiar la contraseña exige la actual, y los fallos cuentan para el mismo bloqueo del login: con una sesión robada no se puede adivinar la contraseña y cambiarla | `ChangePassword` | `test_hardening.py` |
| **Restablecer por un administrador (S9)**: fija una contraseña nueva, cierra sesiones y quita el bloqueo | `ResetPassword` | `test_hardening.py` |

Pendiente: no hay segundo factor (2FA) ni restablecimiento por correo
[POR CONFIRMAR, D-52].

## A08 — Fallas de integridad de software y datos

- Bitácora y movimientos de inventario no se pueden editar ni borrar (disparadores).
- Los respaldos llevan suma SHA-256 y `verificar-restauracion.sh` rechaza uno alterado
  (`test_backups.py`).
- CI corre lint, tipos y pruebas antes de construir las imágenes.

## A09 — Fallas de registro y monitoreo

| Protección | Dónde |
| --- | --- |
| Bitácora de auditoría de escrituras y de accesos sensibles (login, bloqueos, consulta de la bitácora) | `audit` |
| **IP real del cliente detrás de nginx o Render (S9)**: `TRUSTED_PROXIES`; nginx reemplaza `X-Forwarded-For` para que no se pueda falsear | `main.py`, `default.conf` |
| Logs en JSON con `request_id`, sin cuerpo ni parámetros de consulta | `shared/logging.py`, `main.py` |
| Las trazas de errores inesperados no llevan valores: el engine oculta los parámetros SQL y se borran los valores que Postgres o asyncpg copian en sus mensajes (`Key (email)=(…)`, `Failing row contains (…)`, texto entre comillas) | `shared/db.py`, `shared/logging.py` |
| Nuevos eventos S9: `login_locked`, `login_failed` con motivo `blocked`, `login_unlocked`, `password_reset` | `identity` |
| Con `AUDIT_READS=true`, cada lectura de la ficha clínica queda en la bitácora (`record_viewed`: quién, cuándo, IP, paciente y parte vista; sin contenido). Apagado por defecto [POR CONFIRMAR, D-06] | `audit/api/reads.py` |

Pendiente: nadie recibe un aviso cuando hay bloqueos repetidos; se ven en la bitácora
[POR CONFIRMAR, D-58].

## A10 — Falsificación de peticiones del lado del servidor (SSRF)

- La API solo hace peticiones salientes a direcciones fijas de la configuración
  (`SUPABASE_URL`, `SMTP_HOST`); ningún endpoint recibe una URL para visitar.

## Resumen de hallazgos abiertos

| Severidad | Hallazgo | Decisión |
| --- | --- | --- |
| Media | Tráfico HTTP sin cifrar en la red de la clínica | D-54 |
| Alta (frontend) | Dependencias del frontend con vulnerabilidades conocidas; el backend no tiene | D-57 |
| Media | Sin 2FA | D-52 |
| Baja | `/docs` público en la nube | D-53 |
| Baja | Sin CSP en la web | D-56 |
| Baja | Respaldos sin cifrar y en el mismo disco | D-51 |
| Baja | Sin alerta automática por bloqueos repetidos | D-58 |
