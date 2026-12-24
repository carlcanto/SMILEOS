# ADR-0014 — Endurecimiento: límite de intentos, IP real tras el proxy y respaldos probados

- Estado: propuesta [POR CONFIRMAR] (2026-12-12)

## Contexto

S9 cierra los pendientes de seguridad que el documento de la tesis dejó para el final:
nada impedía probar contraseñas una tras otra, la bitácora registraba la IP de nginx y no
la del equipo, la API no enviaba cabeceras de seguridad y no había respaldos ni una
restauración comprobada. El criterio del sprint es "sin hallazgos altos abiertos;
restauración probada".

## Decisión

1. **Límite de intentos en Postgres.** Tabla `login_throttle` con un contador por llave
   (`account:<correo>` e `ip:<dirección>`). La llave se guarda como HMAC-SHA256 con una clave
   derivada de `JWT_SECRET`: la tabla no tiene correos ni IPs legibles. El contador se
   actualiza con un `INSERT ... ON CONFLICT` atómico, así funciona igual con varias
   instancias de la API y sin Redis (como la cola, ADR-0003).
   - Cuenta: 5 fallos en 15 minutos la bloquean 15 minutos. IP: 30 fallos (más alto, porque
     en la clínica todos salen por la misma red) [POR CONFIRMAR, D-49]. El límite por IP
     solo se aplica con `TRUSTED_PROXIES` definido: sin él la API ve la IP de nginx o de
     Render, la misma para todos, y 30 fallos de cualquiera bloquearían a toda la clínica.
   - Bloqueada, la API responde **429 `too_many_attempts`** con `Retry-After`, sin verificar
     la contraseña. El bloqueo va por correo y no por usuario: la respuesta es la misma
     exista o no la cuenta.
   - Un login correcto limpia el contador de la cuenta, no el de la IP.
   - Se registran `login_locked` (con `scope` y minutos) y `login_failed` con motivo
     `blocked`. Un administrador puede quitar el bloqueo (`POST /users/{id}/unlock`).
2. **Restablecer por un administrador.** `POST /users/{id}/reset-password` fija una
   contraseña nueva a otra cuenta, cierra sus sesiones y quita su bloqueo. No hay
   restablecimiento por correo ni 2FA [POR CONFIRMAR, D-52].
3. **IP real.** `TRUSTED_PROXIES` lista los proxies de confianza; la app usa el
   `ProxyHeadersMiddleware` de uvicorn, que toma la dirección más a la derecha que no sea de
   un proxy de confianza. nginx **reemplaza** `X-Forwarded-For` con `$remote_addr` (no lo
   agrega), así un cliente no puede inventar su IP. Uvicorn corre con `--no-proxy-headers`:
   la única regla es la de la app [POR CONFIRMAR, D-50].
4. **Cabeceras en la API** (`shared/security_headers.py`): `nosniff`, `DENY`,
   `no-referrer`, `Permissions-Policy`, CSP `default-src 'none'` en respuestas JSON,
   `Cache-Control: no-store` en `/api/` y HSTS cuando la petición llega por HTTPS. nginx
   quita las cuatro primeras de la API para no duplicarlas con las suyas. `API_DOCS` permite
   apagar `/docs`.
5. **Respaldos con restauración verificada** (`deploy/respaldos/`):
   - `respaldar.sh`: `pg_dump --format=custom` más un `tar` de las imágenes, suma SHA-256 y
     rotación (14 copias).
   - `verificar-restauracion.sh`: restaura en una base temporal, comprueba la suma, la
     versión de las migraciones y que estén todas las tablas, imprime las filas y borra la
     base temporal.
   - `restaurar.sh`: restaura sobre la base de la clínica (pide `--si`), deteniendo la API
     y el worker.
   - Los tres funcionan con Docker Compose o, con `--local`, con los binarios de Postgres;
     así la prueba automática `test_backups.py` restaura de verdad en cada corrida de CI.
6. **Prueba de carga** (`backend/scripts/prueba_carga.py`): usuarios simulados con la
   mezcla de un día de recepción (búsqueda, ficha, cuenta, agenda) y umbral de p95.
7. **Revisión OWASP Top 10** en `docs/seguridad/owasp-top10.md`, con el estado de cada
   riesgo y los hallazgos abiertos.

## Alternativas descartadas

- **Límite en memoria (slowapi o similar):** se pierde al reiniciar y no se comparte entre
  instancias; en Render Free la API se duerme y despierta.
- **Bloquear por usuario en la tabla `users`:** revelaría qué correos existen (solo se
  bloquearían los reales) y no cubre a quien prueba muchos correos.
- **Respaldo con `pg_basebackup`/WAL:** más completo pero más difícil de operar para una
  clínica; `pg_dump` diario basta para el volumen de una clínica [POR CONFIRMAR, D-51].

## Consecuencias

- Un ataque distribuido desde muchas IPs contra una cuenta se detiene en la cuenta; contra
  muchas cuentas con una contraseña común, cada cuenta aguanta 5 intentos cada 15 minutos.
- Quien conozca el correo de otra persona puede bloquearla 15 minutos a propósito; un
  administrador la desbloquea. Es el costo aceptado del bloqueo por cuenta.
- La restauración queda probada en CI; falta acordar la copia fuera del equipo.
- Variables nuevas: `LOGIN_MAX_FAILURES`, `LOGIN_IP_MAX_FAILURES`, `LOGIN_WINDOW_MINUTES`,
  `LOGIN_LOCKOUT_MINUTES`, `TRUSTED_PROXIES`, `API_DOCS`.
