# Guía de pruebas de `cc/dev`

Documento acumulativo: cada sprint que entra a `cc/dev` agrega aquí qué cambió, cómo probarlo
a mano y qué resultado se espera en cada paso. Vive solo en `cc/dev` y nunca llega a `main`
(NORMAS.md). Las decisiones que siguen abiertas están en `dev-notas/decisiones-abiertas.md`.

## Antes de probar

Desde `backend/`, con un Postgres vacío:

```bash
uv sync
export DATABASE_URL=postgresql+asyncpg://smileos:smileos@127.0.0.1:5432/smileos
export JWT_SECRET=una-clave-local-de-al-menos-32-caracteres
uv run alembic upgrade head
uv run python -m app.cli create-admin --email admin@clinica.local --name "Admin"
uv run uvicorn app.main:create_app --factory --reload
```

La documentación interactiva queda en `http://127.0.0.1:8000/docs`: allí se puede pulsar
**Authorize** con el token de `POST /api/v1/auth/login` y probar cada endpoint. Con el perfil
local completo (`deploy/`), la API está detrás de nginx en `/api/v1`.

Si ya tiene una base creada con lo que hay en `main` (migración `0003`, con usuarios), no hace
falta empezar de cero: `uv run alembic upgrade head` la lleva a `0014`.
**Espera:** los usuarios y sus roles siguen ahí, entran con la misma contraseña y los campos
nuevos de usuario quedan vacíos. CI lo comprueba en cada cambio con
`test_una_base_de_main_con_usuarios_sube_a_la_ultima`.

Las pruebas automáticas, con una base de pruebas aparte:

```bash
TEST_DATABASE_URL=postgresql+asyncpg://smileos:smileos@127.0.0.1:5432/smileos_test \
  uv run pytest --cov=app
```

Para los ejemplos de esta guía se usan tres usuarios creados por el administrador: uno con rol
`recepcion`, uno `odontologo` y el propio `admin`.

## Cómo preparar el pull request a `main` sin `dev-notas/`

1. Desde `cc/dev`, crear una rama para el pull request, por ejemplo `cc/release-AAAA-MM-DD`.
2. En esa rama, `git rm -r dev-notas` y un commit "chore: quitar dev-notas del pull request".
3. Abrir el pull request de esa rama a `main`.
4. Antes de traer `main` de vuelta a `cc/dev`, marcar el commit que borra `dev-notas/` como ya
   incorporado, sin aplicarlo: `git checkout cc/dev && git merge -s ours cc/release-AAAA-MM-DD`.
   Así la fusión de `main` a `cc/dev` no borra las notas.

Esta receta es una propuesta (ver `decisiones-abiertas.md`, D-01).

El código y `docs/` citan decisiones de este documento como "D-xx"; en `main` esas
referencias quedan sin el documento al que apuntan (D-71).

## Qué hay en `cc/dev` (12-dic)

Los sprints S2 a S9 del plan están completos y con CI en verde. S10 (entrega en la
clínica) y el despliegue en la nube quedan fuera de esta guía.

| Sprint | Terminado cuando (plan de la tesis) | Cómo se comprueba | Sección |
| --- | --- | --- | --- |
| S2 Pacientes | El frontend guarda pacientes en la API | El backend está listo; falta que la web use la API (Virgilio) | S2 |
| S3 Agenda | Dos citas simultáneas son rechazadas por la base | `test_dos_recepcionistas_a_la_vez_solo_una_agenda` | S3 |
| S4 Expediente | El odontograma se guarda y recupera sin perder símbolos | `test_odontograma_se_guarda_y_recupera_sin_perder_simbolos` | S4 |
| S5 Imágenes | La misma prueba pasa con los dos adaptadores | `test_storage.py`: la misma batería con almacenamiento local y Supabase | S5 |
| S6 Finanzas | No hay dos comprobantes con el mismo número bajo carga | `test_veinte_cobros_simultaneos_no_repiten_numero` | S6 |
| S7 Notificaciones | Un correo falla sin internet y sale al volver | `test_correo_falla_sin_internet_y_sale_al_volver` y paso 4 a mano | S7 |
| S8 Auditoría, reportes e inventario | Los reportes coinciden con los datos de prueba | `test_reporte_de_citas_coincide_con_los_datos` | S8 |
| S9 Endurecimiento | Sin hallazgos altos abiertos; restauración probada | `test_backups.py` en cada CI; `docs/seguridad/owasp-top10.md` | S9 |

Antes de probar a mano, `backend/scripts/recorrido.py` recorre en un minuto los pasos
principales contra el stack local y dice cuál falla (sección "Recorrido rápido" al final).

Si hay poco tiempo, un orden sugerido: el login y el bloqueo (S9, pasos 1 a 4), un
paciente con su cita (S2 y S3), el odontograma (S4), un cobro con su comprobante (S6), los
reportes (S8) y un respaldo con su verificación (S9, pasos 9 y 10). Después de S9 vienen
mejoras pequeñas, cada una con su sección al final:

- Seguridad y operación: revisión de dependencias en CI, bloqueo de login en JSON desde
  nginx, límite por IP solo con proxies de confianza, logs sin datos en errores
  inesperados y registro opcional de lecturas de la ficha (ADR-0015).
- Consistencia: anular cobros y documentos con bloqueo, y refresco de sesión atómico.
- Errores corregidos al revisar: comprobante con textos largos, recordatorio de un
  paciente borrado, fase del plan con cobros y cinco errores 500 encontrados con datos al
  azar.
- El recorrido rápido (`backend/scripts/recorrido.py`), que CI también corre contra el
  stack local completo levantado con Docker.
- Base de datos caída o lenta: la API responde 503 sin traza, el worker avisa sin traza y
  hay tiempos de espera de 10 s para conectarse y 30 s por consulta.
- Peticiones demasiado grandes: 413 antes de leerlas.
- Cambiar la contraseña cuenta los fallos para el mismo bloqueo del login.
- La cédula se compara sin espacios y en mayúsculas, para no duplicar pacientes.
- Consultorios y códigos de procedimiento únicos sin distinguir mayúsculas (migración `0014`).
- De noche, las fechas de consentimientos y fases usan el día de Panamá y no el de UTC.
- Una prueba revisa los permisos de todas las rutas: sin sesión y con el rol `soporte`, y
  la tabla de quién puede qué está en `docs/seguridad/matriz-de-permisos.md`.
- Una base con los datos de `main` sube a la última migración y su usuario sigue entrando.
- Errores 404, 405 y 413 con mensaje en español; el código `invalid_field` (que respondía
  400) pasó a ser `validation_error` con 422, como los demás datos inválidos.
- `/docs` con un resumen en español para cada operación.
- El recorrido rápido ahora también cubre evolución, imágenes, alertas e inventario (31 pasos).
- `docs/integracion-frontend.md` dice qué operaciones de la API le tocan a cada pantalla.
- Altas simultáneas con la misma cédula, el mismo correo o el mismo consultorio dejan uno solo.
- CI corre bandit (análisis estático de seguridad) sobre el backend.
- El comprobante cambia comillas tipográficas y guiones largos por los simples.
- Los errores dicen el nombre del campo en español ("El campo «nombre» no puede quedar vacío.")
  y el detalle de un 422 explica en español qué falló.
- La búsqueda de pacientes e inventario también compara sin guiones ni apóstrofos
  ("8123456" encuentra "8-123-456").
- Los movimientos de inventario rechazan un periodo al revés (422 `invalid_period`).
- Pruebas que vigilan que los textos recorten espacios y que el dominio respete sus capas.

Las decisiones nuevas de esta revisión son D-63 (cuánto crece la bitácora), D-64
(citas de un paciente borrado), D-65 (citas de un odontólogo desactivado), D-66 (mensaje
de la web con la base caída), D-67 (tamaño máximo de una petición), D-68 (tiempos de
espera con la base), D-69 (cómo se compara una cédula), D-70 (mayúsculas en consultorios
y procedimientos), D-71 (las referencias "D-xx" que quedarían en `main` sin este archivo)
y D-72 (nombres con letras no latinas en el comprobante), en `dev-notas/decisiones-abiertas.md`.

## Etiquetas de prueba

El commit de `cc/dev` que se prueba en una fecha queda marcado con una etiqueta
`pruebas-AAAA-MM-DD`, para que no cambie mientras se prueba aunque `cc/dev` siga avanzando:
`git fetch --tags && git checkout pruebas-AAAA-MM-DD`.

---

## S2 — Pacientes

**Rama:** `cc/feat-pacientes` · **Migración:** `0006` · **ADR:** 0007

### Qué cambió

- Tablas `patients`, `patient_medical_histories` y `patient_consents`, con RLS activado.
- Endpoints bajo `/api/v1/patients` (roles `admin`, `odontologo` y `recepcion`; `soporte` no
  entra):

| Método y ruta | Qué hace |
| --- | --- |
| `GET /patients?q=&status=&page=&per_page=` | Búsqueda paginada por cédula, nombres o teléfono, sin importar tildes |
| `POST /patients` | Alta de la ficha, con `history` y `consents` opcionales, todo en una transacción |
| `GET /patients/{id}` | Ficha completa: datos, antecedentes, consentimientos vigentes e historial, `is_minor` |
| `PATCH /patients/{id}` | Edita solo los campos enviados |
| `DELETE /patients/{id}` | Borrado lógico (solo `admin`) |
| `POST /patients/{id}/restore` | Restaura una ficha borrada (solo `admin`) |
| `GET` y `PUT /patients/{id}/history` | Antecedentes médicos y odontológicos; `PUT` cambia solo lo enviado |
| `GET` y `POST /patients/{id}/consents` | Consentimientos: el vigente de cada tipo y la historia |

- Cada escritura deja un evento en `audit_log` con los nombres de los campos cambiados, nunca
  sus valores.

### Cómo probarlo

Con la API corriendo y un token de `recepcion` en **Authorize** de `/docs`:

1. `POST /api/v1/patients` con este cuerpo:

   ```json
   {
     "cedula": "8-123-456", "first_name": "José", "last_name": "Pérez",
     "birth_date": "1990-05-12", "sex": "masculino", "phone": "6000-1234", "email": "",
     "history": {"conditions": ["diabetes"], "has_allergies": true,
                 "allergy_description": "Penicilina"},
     "consents": [{"consent_type": "datos", "accepted": true}]
   }
   ```

   **Esperado:** 201. `patient.record_number` es 1 (o el siguiente), `email` es `null`,
   `history.conditions` es `["diabetes"]`, `consents.current.datos.accepted` es `true` e
   `is_minor` es `false`.
2. Repetir el mismo `POST`. **Esperado:** 409 con `error.code = "cedula_already_exists"`.
3. `GET /api/v1/patients?q=jose perez`, luego `?q=PEREZ` y `?q=6000`. **Esperado:** las tres
   devuelven a José en `items`, con `total = 1`.
4. `POST` con `"birth_date"` de mañana. **Esperado:** 422 `invalid_birth_date`.
5. `POST` con `"sex": "x"`. **Esperado:** 422 `validation_error`; `details` dice dónde falló
   (`sex`) pero no repite el valor enviado.
6. `PATCH /api/v1/patients/{id}` con `{"phone": "6999-0000"}`. **Esperado:** 200 con el
   teléfono nuevo; `GET ?q=6999` lo encuentra.
7. `PUT /api/v1/patients/{id}/history` con `{"has_dental_pain": true}`. **Esperado:** 200;
   las alergias del paso 1 siguen ahí.
8. `POST /api/v1/patients/{id}/consents` con
   `{"consents": [{"consent_type": "datos", "accepted": false}]}` y luego
   `GET .../consents`. **Esperado:** `current.datos.accepted` es `false` y `history` tiene dos
   registros, el más reciente primero.
9. Con token de `recepcion`, `DELETE /api/v1/patients/{id}`. **Esperado:** 403.
10. Con token de `admin`, `DELETE /api/v1/patients/{id}`. **Esperado:** 204. Con token de
    `recepcion`, `GET /api/v1/patients/{id}` da 404 y la búsqueda ya no lo muestra. Con token
    de `admin`, `GET /api/v1/patients?include_deleted=true` sí lo muestra con `deleted_at`.
11. Con token de `admin`, `POST /api/v1/patients/{id}/restore`. **Esperado:** 200 y
    `deleted_at` en `null`; vuelve a aparecer en la búsqueda.
12. Con un usuario `soporte`, `GET /api/v1/patients`. **Esperado:** 403.
13. En la base: `SELECT action, details FROM audit_log ORDER BY occurred_at;`. **Esperado:**
    `patient_created`, `patient_updated` con `{"changed": ["phone"]}`,
    `patient_history_updated`, `patient_consent_recorded`, `patient_deleted` y
    `patient_restored`, sin cédulas, nombres ni teléfonos.

### Pruebas automáticas

`tests/test_patients.py` (30 pruebas): acceso por rol, alta en una transacción, cédula única
(también tras un borrado lógico), números de expediente correlativos, búsqueda sin tildes y
paginada, validaciones sin eco del valor, auditoría sin datos, antecedentes por partes,
consentimientos e historia. La prueba de migraciones comprueba que los modelos coinciden y que
las tablas nuevas tienen RLS.

### Lo que todavía no hace

- La foto y los documentos adjuntos del formulario llegan con S5 (D-05).
- El frontend aún guarda pacientes en `localStorage`; conectarlo a esta API es trabajo de
  Virgilio (los nombres de los campos están en D-03 y D-04).

## S3 — Agenda

**Rama:** `cc/feat-agenda` · **Migración:** `0007` · **ADR:** 0008

### Qué cambió

- Tablas `rooms` (consultorios), `dentist_schedules` (horario semanal), `appointments` y
  `notification_outbox` (la cola de recordatorios), con RLS activado. La migración crea la
  extensión `btree_gist`.
- La base rechaza dos citas activas que se solapen para el mismo odontólogo, el mismo
  consultorio o el mismo paciente, aunque lleguen a la vez.
- Cada cita activa deja un recordatorio `pending` en la cola, 24 horas antes (o de inmediato
  si falta menos). Todavía no se envía: eso es S7.
- Nueva variable opcional `CLINIC_TIMEZONE` (por defecto `America/Panama`).
- Endpoints bajo `/api/v1/agenda` (`admin`, `odontologo` y `recepcion`; `soporte` no entra):

| Método y ruta | Qué hace |
| --- | --- |
| `GET /agenda/rooms` | Consultorios activos (`include_inactive=true` para todos) |
| `POST /agenda/rooms`, `PATCH /agenda/rooms/{id}` | Crear, renombrar o desactivar (solo `admin`) |
| `GET` y `PUT /agenda/dentists/{id}/schedule` | Horario semanal por bloques; `PUT` lo reemplaza entero (solo `admin`) |
| `GET /agenda/availability?dentist_id=&date=&duration_minutes=` | Huecos libres del día según horario y citas |
| `GET /agenda/appointments?from=&to=&dentist_id=&patient_id=&status=` | Citas del rango (máximo dos meses), con paciente, odontólogo y consultorio |
| `POST /agenda/appointments` | Nueva cita (`pendiente` o `confirmada`, por defecto `confirmada`) |
| `GET /agenda/appointments/{id}` | Una cita |
| `PATCH /agenda/appointments/{id}` | Edita una cita activa; si cambia hora, odontólogo o consultorio, revisa el solape y rehace el recordatorio |
| `POST /agenda/appointments/{id}/status` | `confirmada`, `atendida`, `no_asistio` o `cancelada` (con `reason`) |
| `POST /agenda/appointments/{id}/reschedule` | La cita queda `reprogramada` y devuelve la nueva, enlazada |

Estados y cambios permitidos: `pendiente → confirmada | cancelada`;
`confirmada → atendida | no_asistio | cancelada`. `atendida` y `no_asistio` solo cuando la
cita ya empezó. Las horas van con zona horaria y en múltiplos de 5 minutos.

### Cómo probarlo

Con la API corriendo, un token de `admin` y otro de `recepcion` en **Authorize** de `/docs`,
un odontólogo creado en S1 (anote su `id`) y un paciente de S2 (anote su `id`). Use un lunes
futuro; aquí `2026-12-14`.

1. Como `admin`, `POST /api/v1/agenda/rooms` con `{"name": "Sillón 1"}`. **Espera:** 201.
   Repetirlo da 409 `room_name_exists`.
2. Como `admin`, `PUT /api/v1/agenda/dentists/{odontólogo}/schedule` con
   `{"blocks": [{"weekday": 0, "start": "08:00", "end": "12:00"}]}`. **Espera:** 200.
   Con `recepcion` da 403.
3. `GET /api/v1/agenda/availability?dentist_id={odontólogo}&date=2026-12-14`.
   **Espera:** ocho huecos de 30 minutos, de 08:00 a 11:30 hora de Panamá (13:00Z a 16:30Z).
4. Como `recepcion`, `POST /api/v1/agenda/appointments`:

   ```json
   {
     "patient_id": "<paciente>", "dentist_id": "<odontólogo>", "room_id": "<sillón>",
     "starts_at": "2026-12-14T09:00:00-05:00", "ends_at": "2026-12-14T09:30:00-05:00",
     "reasons": ["Limpieza dental"], "treatment_type": "Profilaxis"
   }
   ```

   **Espera:** 201, `status: confirmada`, con nombre del paciente, del odontólogo y del
   consultorio. Repita el paso 3: el hueco de las 09:00 ya no aparece.
5. Revise la cola: `SELECT kind, status, available_at, payload FROM notification_outbox;`
   **Espera:** una fila `appointment_reminder`, `pending`, para el 13 de diciembre a las
   09:00 de Panamá, y en `payload` solo el `appointment_id`.
6. Otra cita del mismo odontólogo a las 09:15 con otro paciente. **Espera:** 409
   `dentist_busy`, y en la base sigue habiendo una sola cita y una sola fila en la cola.
   A las 09:30 sí entra (los intervalos no incluyen el final).
7. La misma hora, con otro odontólogo y el mismo sillón. **Espera:** 409 `room_busy`. Con el
   mismo paciente y sin sillón: 409 `patient_busy`.
8. Una cita en el pasado da 422 `appointment_in_past`; con `"reasons": ["Otro"]` sin
   `other_reason` da 422 `required_field`; `ends_at` igual a `starts_at` da 422
   `invalid_period`.
9. `PATCH` la cita del paso 4 con `{"observations": "Trae radiografía"}`. **Espera:** 200 y
   la cola sin cambios. Muévala con `starts_at`/`ends_at` al martes: el recordatorio viejo
   pasa a `cancelled` y aparece uno nuevo `pending`.
10. `POST .../reschedule` con nueva hora y `"reason": "Llega tarde"`. **Espera:** 201 con
    una cita nueva cuyo `rescheduled_from_id` es la original; la original queda
    `reprogramada`. Reprogramarla otra vez da 409 `appointment_closed`.
11. `POST .../status` con `{"status": "cancelada"}` sin `reason`: 422. Con `reason`: 200, el
    recordatorio pasa a `cancelled` y el horario queda libre.
12. `POST .../status` con `{"status": "atendida"}` en una cita futura: 409
    `appointment_not_started`.
13. `GET /api/v1/agenda/appointments?from=2026-12-14T00:00:00-05:00&to=2026-12-21T00:00:00-05:00`
    con y sin `status=cancelada`. **Espera:** las citas de la semana, ordenadas por hora.
14. En `audit_log`: `room_created`, `dentist_schedule_set`, `appointment_created`,
    `appointment_updated` (solo nombres de campos), `appointment_status_changed`
    (`from`/`to`) y `appointment_rescheduled`. Ninguna guarda motivos ni observaciones.

### Pruebas automáticas

`backend/tests/test_agenda.py` (29 pruebas). La que cumple el criterio del sprint es
`test_dos_recepcionistas_a_la_vez_solo_una_agenda`: dos transacciones simultáneas piden la
misma hora y solo una queda. `test_la_restriccion_vale_aunque_se_escriba_directo_en_la_base`
comprueba que la garantía es de la base, no del código.

### Lo que todavía no hace

- No envía los recordatorios (S7): solo los deja en la cola.
- El frontend aún guarda las citas en `localStorage`; conectarlo es trabajo de Virgilio.
- No impide agendar fuera del horario del odontólogo (D-13).

## S4 — Expediente clínico

**Rama:** `cc/feat-expediente` · **Migración:** `0008` · **ADR:** 0009

### Qué cambió

- Tablas `procedure_catalog`, `treatment_plans`, `treatment_plan_items`, `evolutions`,
  `evolution_addenda`, `clinical_documents` y `dental_charts`, con RLS activado.
- Las evoluciones firmadas y sus adendas no se pueden cambiar ni borrar: lo impide la base.
- Firmar una evolución con `appointment_id` deja la cita `atendida` en la misma operación.
- El odontograma y el periodontograma se guardan como datos validados y por versiones.
- Endpoints bajo `/api/v1/clinical` (permisos en D-18):

| Método y ruta | Qué hace | Quién |
| --- | --- | --- |
| `GET /clinical/procedures` | Catálogo activo (`include_inactive=true` para todo) | personal clínico |
| `POST /clinical/procedures`, `PATCH /clinical/procedures/{id}` | Crear, editar o desactivar | `admin` |
| `GET` y `POST /clinical/patients/{id}/plans` | Planes del paciente; crear uno con sus fases | ver: personal clínico; crear: odontólogo o admin |
| `GET` y `PATCH /clinical/plans/{id}` | Ver; cambiar título o notas | igual |
| `POST /clinical/plans/{id}/items` | Agregar una fase | odontólogo o admin |
| `PATCH` y `DELETE /clinical/plans/{id}/items/{item}` | Editar una fase; borrar solo si está `propuesto` | odontólogo o admin |
| `GET` y `POST /clinical/patients/{id}/evolutions` | Evoluciones (más reciente primero); firmar una | odontólogo o admin |
| `GET /clinical/evolutions/{id}`, `POST .../addenda` | Ver; agregar adenda | odontólogo o admin |
| `GET` y `POST /clinical/patients/{id}/documents` | Documentos; emitir uno | odontólogo o admin |
| `GET /clinical/documents/{id}`, `POST .../void` | Ver; anular con motivo | odontólogo o admin |
| `GET` y `PUT /clinical/patients/{id}/odontogram` | Última versión (o `null`); guardar versión nueva | odontólogo o admin |
| `GET .../odontogram/history`, `GET /clinical/odontogram/versions/{id}` | Historial; una versión | odontólogo o admin |
| Lo mismo con `periodontogram` | La respuesta trae además `summary` | odontólogo o admin |

Formato del odontograma (D-19, D-20):

```json
{
  "dentition": "permanente",
  "teeth": [
    {"tooth": 16, "findings": ["endodoncia", "corona"]},
    {"tooth": 26, "surfaces": {"O": "caries", "M": "obturacion_resina"}, "note": "Control"}
  ]
}
```

`dentition` es `permanente` (11–48), `temporal` (51–85) o `mixta`. Hallazgos del diente:
`ausente`, `extraido`, `extraccion_indicada`, `implante`, `corona`, `corona_indicada`,
`endodoncia`, `endodoncia_indicada`, `protesis_fija`, `protesis_removible`, `fracturado`,
`en_erupcion`, `retenido`, `movilidad`. Superficies `O`, `M`, `D`, `V`, `L` con
`caries`, `obturacion_resina`, `obturacion_amalgama`, `obturacion_ionomero`,
`obturacion_temporal`, `sellante`, `sellante_indicado`, `fractura`, `desgaste`.

Periodontograma (solo dientes permanentes; seis sitios en el orden de D-21):

```json
{"teeth": [{"tooth": 16, "probing_depth": [3, 4, 6, 2, 2, 2],
            "gingival_margin": [0, 0, 0, -1, 0, 0],
            "bleeding": [true, true, false, false, false, false],
            "mobility": 1}]}
```

### Cómo probarlo

Necesita un token de `admin`, uno de un usuario `odontologo` y uno de `recepcion`, y un
paciente de S2 (anote su `id`).

1. Como `admin`, `POST /api/v1/clinical/procedures` con
   `{"code": "D2391", "name": "Resina una superficie", "default_price": "45.00"}`.
   **Espera:** 201. Repetirlo da 409 `procedure_code_exists`; como odontólogo da 403.
2. Como odontólogo, `POST /api/v1/clinical/patients/{paciente}/plans`:

   ```json
   {"title": "Rehabilitación", "items": [
     {"phase": "Fase 1", "description": "Profilaxis", "estimated_cost": "40.00"},
     {"phase": "Fase 2", "description": "Resinas", "teeth": [26, 36],
      "estimated_cost": "90.00", "procedure_id": "<procedimiento>"}
   ]}
   ```

   **Espera:** 201, `total_estimated: "130.00"`, `progress_percent: 0`, fases 1 y 2. Como
   `recepcion` el `GET` del plan funciona y el `POST` da 403.
3. `PATCH .../plans/{plan}/items/{fase 1}` con `{"status": "completado"}`. **Espera:**
   `progress_percent: 50` y `end_date` con la fecha de hoy. Con `"teeth": [19]` da 422
   `invalid_teeth`.
4. `DELETE` de la fase 1: 409 `plan_item_locked` (ya no está propuesta). Agregue una fase
   nueva con `POST .../items` y bórrela: 200.
5. Agende una cita confirmada del paciente (S3) y, para no esperar, muévala al pasado en
   la base: `UPDATE appointments SET starts_at = now() - interval '1 hour', ends_at = now()
   - interval '30 minutes' WHERE id = '<cita>';`
6. Como odontólogo, `POST /api/v1/clinical/patients/{paciente}/evolutions`:

   ```json
   {"findings": "Caries oclusal en 26", "procedure": "Resina 26 O",
    "instructions": "No comer en dos horas", "signature_name": "Dra. Marta Cruz",
    "confirmed": true, "appointment_id": "<cita>",
    "plan_item_id": "<fase 2>", "plan_item_status": "completado"}
   ```

   **Espera:** 201. La cita queda `atendida` (`GET /api/v1/agenda/appointments/{cita}`), su
   recordatorio pasa a `cancelled` y la fase 2 queda `completado` con fechas. Sin
   `confirmed: true` da 422; como `recepcion`, 403.
7. Repita el paso 6 con la misma cita: 409 `evolution_already_recorded`. Agregue una adenda
   con `POST /api/v1/clinical/evolutions/{evolución}/addenda` y `{"text": "Se indicó
   flúor"}`: 201 con la adenda en la lista.
8. En la base: `UPDATE evolutions SET findings = 'x';` y `DELETE FROM evolutions;`.
   **Espera:** las dos fallan con "la nota clinica firmada es de solo insercion".
9. Una evolución con la cita de otro paciente da 422 `appointment_patient_mismatch` y no
   cambia la cita.
10. `POST /api/v1/clinical/patients/{paciente}/documents` con
    `{"document_type": "receta", "title": "Receta", "content": "Ibuprofeno 400 mg"}`.
    **Espera:** 201. Anúlelo con `POST .../documents/{id}/void` y `{"reason": "Dosis"}`:
    200; anularlo otra vez da 409 `document_already_voided`.
11. `PUT /api/v1/clinical/patients/{paciente}/odontogram` con `{"data": <el ejemplo de
    arriba>}`. **Espera:** 201 y el mismo `data` de vuelta, con todos los hallazgos y
    superficies. `GET` del mismo endpoint lo devuelve igual. Guarde otra versión distinta y
    revise `.../odontogram/history`: dos versiones, la más reciente primero; la primera se
    ve completa en `/api/v1/clinical/odontogram/versions/{id}`.
12. Odontograma inválido: diente `19`, diente `55` con `"dentition": "permanente"`,
    superficie `"X"`, condición `"corona"` en una superficie o un campo extra. **Espera:**
    422 en cada caso, sin el valor enviado en la respuesta.
13. `PUT .../periodontogram` con el ejemplo de arriba. **Espera:** 201 con `summary`:
    `sites_4mm_or_more: 2`, `sites_6mm_or_more: 1`, `bleeding_percent: 33.3`.
14. En `audit_log`: `procedure_created`, `treatment_plan_created`,
    `treatment_plan_item_updated`, `evolution_signed`, `evolution_addendum_added`,
    `clinical_document_issued`, `clinical_document_voided`, `odontogram_recorded` y
    `periodontogram_recorded`. Ninguna guarda hallazgos, procedimientos, dosis ni dientes.

### Pruebas automáticas

`backend/tests/test_clinical.py` (10 pruebas). La que cumple el criterio del sprint es
`test_odontograma_se_guarda_y_recupera_sin_perder_simbolos`. También
`test_evolucion_firmada_atiende_la_cita_y_no_se_edita` (cita atendida en la misma
operación y disparadores de la base) y `test_evolucion_con_cita_que_no_corresponde` (nada
queda a medias si falla).

### Lo que todavía no hace

- No genera PDF de recetas ni documentos: el frontend arma la impresión (D-24).
- No adjunta radiografías ni fotos al expediente: eso es S5.
- No registra quién consultó un expediente (solo escrituras); se revisa en S8.

## S5 — Imágenes

**Rama:** `cc/feat-imagenes` · **Migración:** `0009` · **ADR:** 0010

### Qué cambió

- Tabla `images` (datos de cada imagen, con RLS). El archivo va al almacenamiento elegido
  por `STORAGE_BACKEND`: `local` (volumen `uploads`) o `supabase` (bucket privado).
- Variables nuevas: `MAX_UPLOAD_MB` (20), y en la nube `SUPABASE_URL`,
  `SUPABASE_SERVICE_ROLE_KEY` y `STORAGE_BUCKET` (`smileos-images`). Ver D-29.
- Dependencias nuevas del backend: `httpx` y `python-multipart` (hay que reconstruir la
  imagen Docker).
- Endpoints (personal clínico; borrar solo `admin`; ver D-25):

| Método y ruta | Qué hace |
| --- | --- |
| `POST /api/v1/patients/{id}/images` | Sube una imagen (multipart: `file`, `kind`, y opcionales `taken_on`, `teeth`, `notes`, `appointment_id`) |
| `GET /api/v1/patients/{id}/images` | Lista (más reciente primero); filtros `kind` e `include_deleted` |
| `GET /api/v1/images/{id}` | Datos de una imagen |
| `GET /api/v1/images/{id}/content` | El archivo (solo con sesión) |
| `PATCH /api/v1/images/{id}` | Cambiar `kind`, `taken_on`, `teeth` o `notes` |
| `POST /api/v1/images/{id}/delete` | Borrado lógico con `reason` (solo `admin`) |

### Cómo probarlo

Reconstruya la imagen del backend (`docker compose ... up -d --build`) y aplique la
migración. Necesita un paciente de S2 y una radiografía o foto cualquiera (JPEG o PNG).

1. En `/docs`, `POST /api/v1/patients/{paciente}/images` con `file` = su JPEG y
   `kind` = `radiografia_panoramica`; agregue `teeth` dos veces (16 y 26). **Espera:** 201
   con `content_type: image/jpeg`, `size_bytes`, `sha256`, `teeth: [16, 26]` y
   `content_url`.
   Con curl:

   ```bash
   curl -X POST http://localhost/api/v1/patients/<paciente>/images \
     -H "Authorization: Bearer <token>" \
     -F "file=@pano.jpg" -F "kind=radiografia_panoramica" -F "teeth=16" -F "teeth=26"
   ```

2. Abra `content_url` con el token (curl `-o copia.jpg`). **Espera:** el mismo archivo
   (compare con `sha256sum`), con `Cache-Control: private, no-store`. Sin token: 401.
3. Revise dónde quedó: `docker compose ... exec api ls -R /srv/uploads/patients`.
   **Espera:** `patients/<paciente>/<imagen>.jpg`, sin el nombre original del archivo.
4. Suba un PDF o un `.txt` renombrado a `.jpg`. **Espera:** 415 `unsupported_file_type`
   (se mira el contenido, no el nombre). Un archivo vacío: 422 `empty_file`. Uno de más de
   20 MB: 413 `file_too_large` (o 413 de nginx si pasa de 25 MB).
5. `teeth=19`: 422 `invalid_teeth`. Un paciente que no existe: 404 `patient_not_found`.
   Una cita de otro paciente en `appointment_id`: 422 `appointment_patient_mismatch`.
6. `PATCH /api/v1/images/{id}` con `{"kind": "radiografia_periapical", "teeth": [36]}`.
   **Espera:** 200 con los cambios.
7. Como odontólogo, `POST /api/v1/images/{id}/delete` con `{"reason": "Paciente
   equivocado"}`: 403. Como `admin`: 204; la imagen ya no aparece en la lista ni se
   descarga (404), pero sí con `include_deleted=true`. El archivo sigue en el volumen.
8. Con un usuario `soporte`: 403 en todo.
9. **Nube (cuando Carlos configure Render):** con `STORAGE_BACKEND=supabase`,
   `SUPABASE_URL` y `SUPABASE_SERVICE_ROLE_KEY`, repita 1 y 2. **Espera:** en Supabase,
   Storage muestra el bucket `smileos-images` (privado) con el archivo bajo `patients/`.
   Sin esas variables la API arranca y la subida responde 503 `storage_unavailable`.
10. En `audit_log`: `image_uploaded` (tipo, tamaño, paciente; sin el nombre del archivo),
    `image_updated` (nombres de campos) e `image_deleted`.

### Pruebas automáticas

`backend/tests/test_storage.py` corre la misma batería con los dos adaptadores (con un
Supabase falso, sin red), que es el criterio del sprint. `backend/tests/test_imaging.py`
corre también la API completa con cada adaptador.

### Lo que todavía no hace

- No genera miniaturas ni convierte DICOM para verlo en el navegador: el DICOM se descarga.
- No borra físicamente archivos (D-28).

## S6 — Finanzas

**Rama:** `cc/feat-finanzas` · **Migración:** `0010` · **ADR:** 0011

### Qué cambió

- Tablas `payments` (cobros, con número de comprobante de una secuencia y clave de
  idempotencia única) y `cash_closures` (cierres de caja), ambas con RLS. Un disparador
  impide borrar o editar cobros.
- Variables nuevas (opcionales): `CLINIC_NAME`, `CLINIC_TAX_ID`, `CLINIC_ADDRESS` y
  `CLINIC_PHONE`, para el encabezado del comprobante.
- Dependencia nueva del backend: `fpdf2` (reconstruir la imagen Docker).
- Endpoints (cobran y consultan admin, odontólogo y recepción; ver D-34):

| Método y ruta | Qué hace |
| --- | --- |
| `POST /api/v1/payments` | Registra un cobro. Requiere la cabecera `Idempotency-Key` |
| `GET /api/v1/payments?from=&to=&method=` | Cobros de un periodo |
| `GET /api/v1/payments/{id}` | Un cobro |
| `GET /api/v1/payments/{id}/receipt` | Comprobante en PDF |
| `POST /api/v1/payments/{id}/void` | Anula (solo admin, con `reason`, antes del cierre) |
| `GET /api/v1/patients/{id}/payments` | Cobros del paciente |
| `GET /api/v1/patients/{id}/account` | Estado de cuenta: aprobado, realizado, pagado y saldo |
| `GET /api/v1/cash-closures/preview` | Lo que entraría al cierre ahora (recepción y admin) |
| `POST /api/v1/cash-closures` | Cierra la caja, con `counted_cash` opcional |
| `GET /api/v1/cash-closures` y `/{id}` | Cierres anteriores y su detalle |

### Cómo probarlo

Reconstruya el backend y aplique la migración. Necesita un paciente (S2) y, para el saldo,
un plan de tratamiento (S4).

1. Cobro como recepción (en `/docs` agregue la cabecera; con curl):

   ```bash
   curl -X POST http://localhost/api/v1/payments \
     -H "Authorization: Bearer <token>" -H "Content-Type: application/json" \
     -H "Idempotency-Key: prueba-0001" \
     -d '{"patient_id": "<paciente>", "amount": "40.00", "method": "efectivo",
          "concept": "Limpieza dental"}'
   ```

   **Espera:** 201 con `receipt_code: "R-000001"` (o el número que siga).
2. Repita exactamente el mismo comando. **Espera:** 200, el **mismo** `id` y la cabecera
   `Idempotent-Replayed: true`. No se crea otro cobro.
3. Repítalo cambiando `amount` a `41.00`. **Espera:** 422 `idempotency_key_reused`.
4. Sin la cabecera, con monto `0`, negativo o con tres decimales, o con `method` inválido:
   422, y la respuesta no repite el valor enviado.
5. Abra `receipt_url` en el navegador (con token) o con curl `-o r.pdf`. **Espera:** PDF
   A5 con el nombre de la clínica, número, fecha en hora de Panamá, paciente, cédula,
   concepto, forma de pago, quién recibió, total `B/. 40.00` y la nota "No es una factura
   fiscal".
6. Cree un plan con un elemento `completado` de 100 y uno `aprobado` de 250, cobre 60
   ligado al primero (`plan_item_id`). `GET /patients/{id}/account`. **Espera:**
   `approved_total 350.00`, `completed_total 100.00`, `paid_total 60.00` (más lo que haya
   cobrado antes), `balance` = realizado − pagado.
7. Anule un cobro como odontólogo: 403. Como admin con `{"reason": "Duplicado"}`: 200. De
   nuevo: 409 `payment_already_voided`. El PDF ahora dice **ANULADO**. El siguiente cobro
   recibe el número siguiente (el anulado no se reutiliza).
8. Como recepción, `GET /cash-closures/preview`: cuenta los cobros abiertos, separa los
   anulados y suma por forma de pago; `expected_cash` es lo cobrado en efectivo.
9. `POST /cash-closures` con `{"counted_cash": "35.00"}`. **Espera:** 201 con totales y
   `difference` = contado − esperado. Un segundo cierre enseguida: 409 `nothing_to_close`.
   Anular un cobro ya cerrado: 409 `payment_closed`.
10. En la base: `UPDATE payments SET amount = 1;` o `DELETE FROM payments;` fallan
    ("no se modifican" / "no se borran").
11. `audit_log`: `payment_registered`, `payment_voided` y `cash_closed`, sin montos ni
    conceptos.

### Pruebas automáticas

`backend/tests/test_finance.py`. El criterio del sprint lo cubre
`test_veinte_cobros_simultaneos_no_repiten_numero` (20 cobros a la vez, 20 números
distintos); además `test_misma_clave_a_la_vez_cobra_una_sola_vez` y
`test_dos_cierres_a_la_vez_no_cuentan_el_mismo_cobro`.

### Lo que todavía no hace

- No emite factura fiscal ni calcula ITBMS (D-30, D-32).
- No hay devoluciones como movimiento propio: se anula antes del cierre.
- No cobra en línea: la conciliación con banco o Yappy es manual.

## S7 — Notificaciones

**Rama:** `cc/feat-notificaciones` · **Migración:** `0011` · **ADR:** 0012

### Qué cambió

- El worker ya entrega los recordatorios que la agenda deja en la cola (24 h antes de la
  cita). Cada recordatorio sale como **alerta en pantalla** para el personal y, si el
  paciente tiene correo y hay SMTP configurado, como **correo**.
- Si el correo falla por falta de red, el mensaje queda `failed` y se reintenta solo,
  con espera creciente (30 s, 1, 2, 4... min, tope 30 min). Tras 20 intentos, o si el
  servidor rechaza la dirección, queda `dead` y aparece una alerta "no se pudo enviar".
- Tabla nueva `staff_alerts` (con RLS) y columna `result` en `notification_outbox`.
- Variables nuevas: `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`,
  `SMTP_FROM`, `SMTP_STARTTLS`, `SMTP_SSL`, `NOTIFICATION_MAX_ATTEMPTS` y, para la nube,
  `WORKER_IN_API=true` (la API procesa la cola porque Render Free no tiene worker).
- Endpoints:

| Método y ruta | Qué hace |
| --- | --- |
| `GET /api/v1/alerts?unread=true&limit=50` | Alertas en pantalla y cuántas faltan por leer (admin, odontólogo, recepción) |
| `POST /api/v1/alerts/{id}/read` | Marca una como leída |
| `POST /api/v1/alerts/read-all` | Marca todas como leídas |
| `GET /api/v1/notifications?status=failed` | Cola con conteo por estado, sin contenido (admin) |
| `POST /api/v1/notifications/{id}/retry` | Reencola un mensaje `failed` o `dead` (admin) |
| `POST /api/v1/notifications/test-email` | Encola un correo de prueba `{"to": "..."}` (admin) |

### Qué probar

Preparación: `docker compose ... up -d --build` y `alembic upgrade head`. Para probar el
correo sin una cuenta real se puede usar un servidor de pruebas como MailHog o Mailpit
(puerto 1025, `SMTP_STARTTLS=false`), o una cuenta Gmail con contraseña de aplicación
(`smtp.gmail.com`, 587).

1. Sin SMTP configurado, como admin `POST /notifications/test-email`. **Espera:** 409
   `email_not_configured`.
2. Configure SMTP, reinicie `api` y `worker`, y repita con su correo. **Espera:** 202 y
   el correo "Prueba de correo" llega en menos de un minuto. `GET /notifications`:
   `counts` con `sent: 1`.
3. Cree un paciente **con correo** y una cita para dentro de 2 horas (el recordatorio
   sale de inmediato porque falta menos de 24 h). **Espera:** en el siguiente ciclo del
   worker (`WORKER_POLL_SECONDS`, 30 s) llega el correo con el día, la hora de Panamá y el
   odontólogo, y `GET /alerts` muestra la alerta "Recordatorio: cita de ...".
4. **Criterio del sprint, sin internet:** apague la red del equipo (o ponga un
   `SMTP_HOST` inexistente y reinicie el worker) y cree otra cita. **Espera:** en
   `GET /notifications?status=failed` el mensaje con `last_error: smtp_unreachable` y
   `attempts` subiendo; la alerta en pantalla sí aparece. Vuelva a conectar (o corrija
   `SMTP_HOST`). **Espera:** sin hacer nada más, al vencer la espera el estado pasa a
   `sent` y llega el correo. La alerta no se duplica.
5. Paciente **sin correo**: solo alerta en pantalla; `result.email` =
   `skipped_no_address`.
6. Cancele una cita antes de que salga su recordatorio. **Espera:** el mensaje queda
   `cancelled` y no llega nada.
7. Ponga `NOTIFICATION_MAX_ATTEMPTS=2` con SMTP caído. **Espera:** tras dos intentos
   `dead` y una alerta "No se pudo enviar ...". `POST /notifications/{id}/retry` lo deja
   `pending` con 0 intentos; repetirlo sobre uno `sent` da 409.
8. Como odontólogo o recepción: `GET /alerts` sí, `GET /notifications` 403. Como
   soporte: ambos 403.
9. `audit_log`: `notification_sent`, `notification_dead`, `notification_requeued` y
   `test_email_requested`, sin direcciones ni texto del correo.

### Pruebas automáticas

`backend/tests/test_notifications.py`. El criterio del sprint lo cubre
`test_correo_falla_sin_internet_y_sale_al_volver`; además
`test_dos_workers_no_envian_el_mismo_mensaje` (tres workers a la vez, diez mensajes, diez
correos) y `test_la_api_puede_procesar_la_cola` (`WORKER_IN_API`).

### Lo que todavía no hace

- No envía WhatsApp ni SMS (D-38).
- No hay casilla de consentimiento para recordatorios (D-37).
- Las alertas no llegan en tiempo real: el frontend las consulta cada cierto tiempo.

## S8 — Auditoría, reportes e inventario

**Rama:** `cc/feat-reportes-inventario` · **Migración:** `0012` · **ADR:** 0013

### Qué cambió

- **Bitácora consultable** (solo admin): filtros por fecha, usuario, acción y entidad, con
  paginación por cursor. Cada consulta queda registrada.
- **Reportes** (solo leen; días completos en hora de Panamá; sin fechas = del día 1 del
  mes a hoy; hasta 366 días):
  - Citas: por estado, por odontólogo, por día, tasa de inasistencia, tasa de
    cancelación y los 10 motivos más frecuentes.
  - Ingresos: total cobrado sin anulados, por forma de pago y por día, promedio, pacientes
    que pagaron y anulados aparte.
  - Pacientes: nuevos del periodo, activos en total y atendidos en el periodo.
- **Inventario**: productos (código, categoría, unidad, mínimo, costo, proveedor, lote,
  vencimiento, ubicación) y movimientos (inicial, entrada, salida, ajuste por conteo). La
  existencia es la suma de los movimientos; los movimientos no se editan ni se borran.
- Tablas nuevas `inventory_items` e `inventory_movements` (con RLS) e índice nuevo en
  `audit_log`. Sin variables de entorno nuevas.
- Endpoints:

| Método y ruta | Qué hace |
| --- | --- |
| `GET /api/v1/audit-log?from=&to=&actor_user_id=&action=&entity_type=&entity_id=&limit=&cursor=` | Bitácora (admin) |
| `GET /api/v1/reports/appointments?from=&to=&dentist_id=` | Reporte de citas (admin, odontólogo) |
| `GET /api/v1/reports/income?from=&to=` | Reporte de ingresos (admin) |
| `GET /api/v1/reports/patients?from=&to=` | Reporte de pacientes (admin, odontólogo) |
| `GET /api/v1/inventory/items?q=&category=&stock=&include_archived=` | Productos con existencias; `stock`: todos, disponible, bajo, agotado, vencimiento |
| `POST /api/v1/inventory/items` | Alta (admin, recepción), con `initial_quantity` opcional |
| `GET` y `PATCH /api/v1/inventory/items/{id}` | Ver y editar datos (no la existencia) |
| `POST /api/v1/inventory/items/{id}/archive` | Retirar (admin) |
| `POST /api/v1/inventory/items/{id}/movements` | `{"kind": "entrada" \| "salida" \| "ajuste", "quantity": ...}` |
| `GET /api/v1/inventory/movements?item_id=&kind=&from=&to=&limit=` | Historial de movimientos |
| `GET /api/v1/inventory/summary` | Activos, bajos, agotados, vencidos, por vencer y valor |

### Qué probar

**Criterio del sprint: los reportes coinciden con los datos de prueba.**

1. Elija un día futuro (por ejemplo el próximo martes) y cree en ese día, con dos
   odontólogos, estas citas: Marta 9:00, 10:00, 11:00, 12:00, 14:00 y 21:00; Luis 9:00,
   10:00 y 11:00. Cámbieles el estado en la base (las citas futuras no se pueden marcar
   atendidas desde la API):
   `UPDATE appointments SET status = 'atendida' WHERE ...` para Marta 9:00 y 10:00 y Luis
   9:00; `no_asistio` para Marta 11:00 y Luis 10:00; `cancelada` (con `cancel_reason`)
   Marta 12:00; `reprogramada` Luis 11:00; `confirmada` Marta 14:00; Marta 21:00 queda
   `pendiente`.
2. `GET /reports/appointments?from=<día>&to=<día>`. **Espera:** `total` 8 (la
   reprogramada no suma), `atendida` 3, `no_asistio` 2, `no_show_rate` `"40.0"`,
   `cancellation_rate` `"12.5"`, Marta 6 citas y Luis 2. La cita de las 21:00 cuenta en
   ese día aunque en UTC ya es el siguiente.
3. Hoy, cobre 40.00 en efectivo, 60.00 por Yappy y 25.50 con tarjeta de crédito (dos
   pacientes), más 10.00 en efectivo que luego anula. `GET /reports/income`. **Espera:**
   `total` `"125.50"`, `count` 3, `average` `"41.83"`, `patients_paying` 2, anulado
   `"10.00"` aparte; la suma de `by_day` da el total.
4. Como odontólogo, ingresos: 403; citas: 200. Como recepción, reportes: 403.
5. `from` mayor que `to`, o más de 366 días: 422 `invalid_period`.

**Bitácora**

6. Como admin, `GET /audit-log?action=patient_created&limit=2`. **Espera:** los dos más
   recientes con el nombre de quien actuó y `next_cursor`; pidiendo con `cursor` sale la
   siguiente página sin repetir. `entity_type=patient&entity_id=<id>` da la historia de
   ese paciente. Como recepción: 403. Un cursor inventado: 422 `invalid_cursor`.

**Inventario**

7. Como recepción, cree "Guantes de nitrilo" (`MAT-001`, bioseguridad, mínimo 6, costo
   8.50, `initial_quantity` 18). **Espera:** 201, `quantity` `"18.00"`, `disponible`,
   `value` `"153.00"`. Otro con `mat-001`: 409 `sku_taken`.
8. Como odontólogo: entrada 2 → 20; salida 14.5 → 5.50 y `bajo`; ajuste a 4 (conteo
   físico) → movimiento de −1.50. Salida de 4.01: 409 `insufficient_stock`. Fecha futura,
   cantidad 0 o `kind` `inicial`: 422.
9. `GET /inventory/items?q=nitrilo`, `?stock=bajo`, `?stock=vencimiento` (cree uno que
   venza en 20 días y otro vencido) y `GET /inventory/summary`: los conteos coinciden con
   lo que creó.
10. Como admin, retire el producto: ya no admite movimientos (409) y su código queda
    libre para uno nuevo. Recepción no puede retirar (403).
11. En la base, `UPDATE inventory_movements SET delta = 50;` o `DELETE ...` fallan.

### Pruebas automáticas

`backend/tests/test_reports.py` (el criterio lo cubre
`test_reporte_de_citas_coincide_con_los_datos` y
`test_reporte_de_ingresos_y_pacientes_de_hoy`) y `backend/tests/test_inventory.py`
(incluye `test_salidas_simultaneas_no_dejan_existencias_negativas`: diez salidas a la vez
sobre 5 unidades, salen cinco y la existencia queda en 0).

### Lo que todavía no hace

- No exporta reportes a Excel o PDF; el frontend los presenta.
- No descuenta insumos al atender una cita ni genera órdenes de compra (D-47).
- No audita las lecturas de la ficha del paciente (D-06). Después se agregó como opción, apagada por defecto: ver "Registro de lecturas de la ficha" al final.

## S9 — Endurecimiento

**Rama:** `cc/feat-endurecimiento` · **Migración:** `0013` · **ADR:** 0014 ·
**Revisión:** `docs/seguridad/owasp-top10.md`

### Qué cambió

- **Límite de intentos de login:** 5 fallos seguidos en 15 minutos bloquean la cuenta 15
  minutos; 30 fallos desde una IP la bloquean igual. Bloqueado, el login responde 429
  `too_many_attempts` con `Retry-After`, exista o no el correo. nginx además corta a más
  de 10 intentos por minuto por IP. La tabla `login_throttle` no guarda correos ni IPs
  legibles. Valores en `LOGIN_MAX_FAILURES`, `LOGIN_IP_MAX_FAILURES`,
  `LOGIN_WINDOW_MINUTES` y `LOGIN_LOCKOUT_MINUTES` (D-49).
- **Admin:** `POST /api/v1/users/{id}/unlock` quita el bloqueo y
  `POST /api/v1/users/{id}/reset-password` (`{"new_password": "..."}`) fija una contraseña
  nueva, cierra sus sesiones y quita el bloqueo. Para su propia cuenta: 409
  `self_password_reset` (use "cambiar contraseña").
- **IP real en la bitácora:** `TRUSTED_PROXIES` (D-50). nginx reemplaza
  `X-Forwarded-For`, así nadie puede inventar su IP.
- **Cabeceras de seguridad** en la API y en nginx; `Cache-Control: no-store` en `/api/`;
  HSTS si llega por HTTPS; `server_tokens off`. `API_DOCS=false` apaga `/docs` (D-53).
- **Respaldos:** `deploy/respaldos/respaldar.sh`, `verificar-restauracion.sh` y
  `restaurar.sh` (base e imágenes, suma SHA-256, 14 copias) (D-51).
- **Prueba de carga:** `backend/scripts/prueba_carga.py`.
- **ZAP:** `deploy/zap-baseline.sh <url>` deja el informe en `deploy/zap-informe/` (D-55).

### Qué probar

**Límite de intentos** (con el stack local, por `http://localhost`)

1. Entre 5 veces con la contraseña mal. **Espera:** 401 las cinco. La sexta, aun con la
   contraseña correcta: 429, mensaje "Demasiados intentos fallidos. Intente de nuevo en 15
   minutos." y cabecera `Retry-After`.
2. Haga lo mismo con un correo que no existe: mismas respuestas.
3. Como admin, en la bitácora: `action=login_failed` (motivo `blocked` en los rechazados) y
   `action=login_locked` con `{"scope": "account", "minutes": 15}`. Ningún registro tiene
   la contraseña.
4. Como admin, `POST /users/{id}/unlock` de esa cuenta: 204 y ya entra.
5. Más de 10 intentos en un minuto desde el mismo equipo: nginx responde 429 aunque la
   cuenta no esté bloqueada.

**Restablecer contraseña**

6. Con la sesión de un usuario abierta, el admin le fija una nueva (`reset-password`):
   204; el refresh de esa sesión da 401; entra con la nueva, no con la vieja. Contraseña
   corta: 422; la del propio admin: 409; como recepción: 403; id inexistente: 404.

**IP real y cabeceras**

7. `curl -i -H 'X-Forwarded-For: 6.6.6.6' -X POST http://localhost/api/v1/auth/login ...`
   **Espera:** en la bitácora la IP es la de su equipo (o la del gateway de Docker), no
   6.6.6.6.
8. `curl -I http://localhost/api/v1/health`: `X-Content-Type-Options: nosniff`,
   `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, cada una
   una sola vez, y sin versión de nginx en `Server`.

**Respaldo y restauración** (criterio del sprint)

9. `deploy/respaldos/respaldar.sh`. **Espera:** en `deploy/respaldos/archivos/` un
   `smileos-<fecha>.dump`, `imagenes-<fecha>.tar.gz` y `suma-<fecha>.sha256`.
10. `deploy/respaldos/verificar-restauracion.sh deploy/respaldos/archivos/smileos-<fecha>.dump`.
    **Espera:** "suma correcta", la última migración (`0014` hoy), todas las tablas y las
    filas por tabla; termina en "Restauración verificada" y borra la base temporal.
11. Cambie un byte del `.dump` y verifique de nuevo: falla por la suma.
12. Ensayo completo en una instalación de prueba (no en la de la clínica): cree un
    paciente, respalde, borre el paciente desde la web, corra
    `deploy/respaldos/restaurar.sh --si <dump>`. **Espera:** el paciente vuelve, las
    imágenes también, y la bitácora sigue sin permitir `UPDATE`/`DELETE`.
13. Para el respaldo diario, cron sugerido:
    `0 22 * * * cd /ruta/SMILEOS && deploy/respaldos/respaldar.sh >> /var/log/smileos-respaldo.log 2>&1`.

**Carga**

14. `cd backend && CARGA_PASSWORD=... uv run python scripts/prueba_carga.py --url http://localhost --email <admin> --usuarios 10 --segundos 60 --sembrar 2000`.
    **Espera:** p95 menor a 500 ms y menos de 1 % de errores (sale con código 0).
    `--sembrar` crea pacientes de prueba: úselo solo en una base de prueba.

Resultados en esta máquina (4 núcleos, un proceso de uvicorn, Postgres 16, a través de
nginx, 2.000 pacientes):

| Usuarios | Duración | Peticiones | p50 | p95 | Máx. | Errores |
|---|---|---|---|---|---|---|
| 10 | 60 s | 2.277 | 8 ms | 13 ms | 69 ms | 0 |
| 50 (pausa 0,1 s) | 30 s | 6.901 | 100 ms | 475 ms | 1.539 ms | 0 |

La clínica usa un equipo; 10 personas a la vez ya es más que su uso real (D-59).

**ZAP** (requiere Docker)

15. `deploy/zap-baseline.sh http://localhost`. **Espera:** informe en
    `deploy/zap-informe/informe.html` sin alertas altas. No se corrió aquí (D-55).

### Pruebas automáticas

`backend/tests/test_hardening.py` (15 pruebas: bloqueo y `Retry-After`, correo
inexistente, tabla sin datos legibles, vencimiento, bloqueo por IP, desbloqueo,
restablecer, `X-Forwarded-For`, cabeceras, HSTS, `/docs` apagado) y
`backend/tests/test_backups.py` (respaldo, verificación, restauración en otra base con el
trigger de la bitácora activo, dump alterado y rotación; se salta si `pg_dump` no coincide
con la versión del servidor).

### Lo que todavía no hace

- No hay 2FA ni restablecimiento por correo (D-52).
- Los respaldos quedan en el mismo equipo hasta acordar dónde copiarlos (D-51).
- La red de la clínica sigue en HTTP (D-54) y la web no tiene CSP (D-56).

## Revisión de dependencias en CI

**Ramas:** `cc/feat-ci-respaldos` y `cc/feat-auditoria-dependencias`

### Qué cambió

- CI corre en cada rama `cc/feat-*` antes de fusionarla en `cc/dev`.
- CI instala `pg_dump` 16 y la prueba de respaldos ya no se puede saltar: la restauración
  queda probada en cada corrida (antes se saltaba en CI por la versión de `pg_dump`).
- Job nuevo `dependencias`: `pip-audit` del backend (bloquea si hay vulnerabilidades
  conocidas) y `npm audit` del frontend (solo informa) (D-57).

### Qué probar

1. En GitHub, Actions, la última corrida de `cc/dev`: el job `backend` dice "309 passed"
   sin "skipped", y el job `dependencias` está en verde.
2. En el paso "Vulnerabilidades conocidas en las dependencias del frontend" se ven las 6
   que hay hoy (1 crítica en `quasar`). No bloquea; es para Virgilio.

## nginx responde el bloqueo de login en JSON

**Rama:** `cc/feat-nginx-429-json`

### Qué cambió

Cuando nginx corta por más de 10 intentos por minuto, responde 429 con el mismo formato
de error de la API (`too_many_attempts`, "Demasiados intentos desde este equipo. Intente
de nuevo en un minuto.") y `Retry-After: 60`, en vez de una página HTML.

### Qué probar

1. Más de 20 intentos seguidos de login en menos de un minuto por `http://localhost`.
   **Espera:** desde el intento 11 aproximadamente, 429 con `Content-Type:
   application/json`, ese cuerpo y las cabeceras de seguridad. Probado aquí con
   `nginx -t` y 25 peticiones seguidas.
2. La web hoy muestra "No se pudo iniciar sesión. Intente de nuevo." en ese caso; mostrar
   el mensaje del bloqueo es decisión de Virgilio (D-61).

## Límite por IP solo con proxies de confianza

**Rama:** `cc/feat-limite-ip-con-proxies`

### Qué cambió

El límite de 30 fallos por IP solo se aplica cuando `TRUSTED_PROXIES` está definido. Sin
esa variable la API ve la IP de nginx o de Render, la misma para todos, y 30 fallos de
cualquiera habrían bloqueado el login de toda la clínica. El límite por cuenta se aplica
siempre. En el stack local `TRUSTED_PROXIES` ya viene definido; en Render hay que agregar
`TRUSTED_PROXIES=*` (`docs/despliegue-nube.md`, paso 3.4).

### Qué probar

1. Stack local (con `TRUSTED_PROXIES` por defecto): los pasos 1 a 5 de S9 dan lo mismo.
2. Con la API sin `TRUSTED_PROXIES` (por ejemplo, en Render antes de agregarla): fallar con
   40 correos distintos y luego entrar con una cuenta válida. **Espera:** entra; en la
   bitácora no hay `login_locked` con `scope` `ip`.

## Logs sin datos en errores inesperados

**Rama:** `cc/feat-logs-sin-datos`

### Qué cambió

Si la base de datos falla de forma inesperada (un error 500), la traza que queda en los
logs ya no incluye los datos enviados: SQLAlchemy oculta los parámetros y se borran los
valores que Postgres y asyncpg copian en sus mensajes (por ejemplo `Key (email)=(…)` o
`Failing row contains (…)`). Quedan el tipo de error, la consulta sin valores y la traza
del código. Antes, un 500 de ese tipo habría escrito en los logs el nombre o el correo del
paciente.

### Qué probar

1. No hay forma normal de provocar un 500 desde la web; la prueba es automática:
   `backend/tests/test_logging_privacy.py` provoca un duplicado, una restricción y una
   conversión inválida con un correo y un nombre, y verifica que no salen en el log.

## Registro de lecturas de la ficha (opcional)

**Rama:** `cc/feat-auditar-lecturas` · **Variable:** `AUDIT_READS` (por defecto `false`)

### Qué cambió

Con `AUDIT_READS=true`, cada vez que alguien abre la ficha de un paciente queda una fila
`record_viewed` en la bitácora: quién, cuándo, desde qué IP, de qué paciente y qué parte
(`patient`, `history`, `consents`, `plans`, `plan`, `evolutions`, `evolution`,
`documents`, `document`, `odontogram`, `odontogram_history`, `periodontogram`,
`periodontogram_history`, `images`, `image`, `image_content`). Nunca el contenido. Una
lectura que falla (404, 403) no se registra. Apagado no cambia nada (D-06).

### Qué probar

1. Con `AUDIT_READS=true` en `deploy/.env` (y `docker compose up -d` de nuevo), abra la
   ficha de un paciente, su odontograma y una imagen.
2. Como admin, `GET /api/v1/audit-log?action=record_viewed&entity_type=patient&entity_id=<id>`.
   **Espera:** una fila por cada lectura, con su nombre, la IP y `details` como
   `{"resource": "odontogram"}` o `{"resource": "image_content", "record_id": "..."}`.
3. Pida una ficha con un id inexistente: 404 y ninguna fila nueva.
4. Con `AUDIT_READS=false` (por defecto) las mismas lecturas no dejan filas.

### Pruebas automáticas

`backend/tests/test_read_audit.py`.

## Anular cobros y documentos con bloqueo

**Rama:** `cc/feat-anular-con-bloqueo`

### Qué cambió

Anular un cobro o un documento clínico ahora bloquea la fila mientras decide. Antes, con
dos clics casi simultáneos (o dos personas a la vez):

- un cobro o un documento podía quedar anulado varias veces, con el motivo de la última
  anulación y una entrada repetida en la bitácora;
- si alguien anulaba un cobro justo cuando otro cerraba la caja, la anulación terminaba
  en error 500 (la base la frenaba, pero sin mensaje claro).

Ahora la primera anulación gana, las demás reciben 409 `payment_already_voided` o
`document_already_voided`, y si el cierre gana, la anulación recibe 409 `payment_closed`.

### Qué probar

1. Es una carrera de milisegundos y no se reproduce a mano con fiabilidad. Lo normal debe
   seguir igual: anular un cobro abierto da 200; anularlo otra vez da 409
   `payment_already_voided`; anular uno que ya entró en un cierre da 409 `payment_closed`.
2. Lo mismo con un documento clínico (receta): 200 la primera vez, 409
   `document_already_voided` la segunda.

### Pruebas automáticas

`backend/tests/test_finance.py` (20 anulaciones a la vez; anulaciones y cierres a la vez,
con el cierre cuadrado) y `backend/tests/test_clinical.py` (10 anulaciones a la vez de una
receta).

## Refresco de sesión atómico

**Rama:** `cc/feat-refresh-atomico`

### Qué cambió

Antes, si el mismo token de refresco llegaba dos o más veces casi a la vez (por ejemplo,
alguien que lo robó y lo usa al mismo tiempo que el dueño), cada petición recibía una
sesión nueva y válida, y la detección de reuso no se enteraba. Ahora solo la primera
rota el token; las demás cuentan como reuso: responden 401, se cierran todas las sesiones
de esa cuenta y queda `refresh_reuse_detected` en la bitácora.

### Qué probar

1. Uso normal: dejar la web abierta más de 15 minutos y seguir trabajando. **Espera:** la
   sesión se renueva sola, como antes (la web agrupa los refrescos de una pestaña).
2. Dos pestañas con la misma sesión es un caso aparte: cada pestaña guarda su propio
   token al iniciar sesión, así que no comparten token y no se cierran entre sí.

### Pruebas automáticas

`backend/tests/test_identity_auth.py`: cinco refrescos simultáneos con el mismo token
dan una sola sesión, cuatro rechazos y la alarma de reuso.

## Recorrido rápido antes de probar a mano

**Rama:** `cc/feat-recorrido` · **Script:** `backend/scripts/recorrido.py`

### Qué cambió

Un script que hace contra la API local los pasos principales de esta guía y marca cada uno
como bien o falla: usuarios, paciente y búsqueda, cita y choque de horario, disponibilidad,
odontograma y su permiso, evolución firmada, subida y descarga de una imagen, cobro con doble
clic, comprobante PDF, anulación, alertas, alta y salida de inventario, reporte, bitácora,
rotación y reuso del refresco, bloqueo y desbloqueo. Crea sus propios datos con
nombres únicos (correos `@recorrido.local`, paciente "José Recorrido …") y anula el cobro
que hace; no cierra la caja ni toca lo que ya exista. Solo acepta direcciones locales.

### Qué probar

1. Con el stack local arriba (`docker compose up -d`), desde `backend/`:

   ```
   ADMIN_PASSWORD='<contraseña del admin>' uv run python scripts/recorrido.py --email <correo del admin>
   ```

   **Espera:** "31 de 31 pasos bien" y código de salida 0. Si un paso falla, muestra la
   respuesta de la API. Probado aquí sobre una base limpia.
2. Va directo a la API (`http://127.0.0.1:8001`), no por nginx: el límite de nginx de 10
   inicios de sesión por minuto cortaría el recorrido. Si se corre dos veces en menos de
   un minuto no pasa nada, porque cada corrida usa usuarios nuevos.
3. Los datos que deja son de prueba; en la base de la clínica no se corre.

## Comprobante con textos largos

**Rama:** `cc/feat-comprobante-textos-largos`

### Qué cambió

- El nombre y la dirección de la clínica (`CLINIC_NAME`, `CLINIC_ADDRESS`) se parten en
  varias líneas en lugar de salirse por el borde derecho del comprobante.
- Los valores (paciente, concepto, referencia) se alinean a la izquierda; antes se
  justificaban y un nombre corto quedaba con espacios enormes entre palabras.
- El total, la marca de ANULADO y la leyenda "No es una factura fiscal" van siempre juntos:
  si el contenido es tan largo que no caben, pasan juntos a una segunda hoja.

### Qué probar

1. Con `CLINIC_NAME` largo (por ejemplo "Clínica Odontológica Sonrisa Brillante del Interior
   de Panamá S.A."), registre un cobro y abra `GET /api/v1/payments/{id}/receipt`.
   **Espera:** el nombre completo en dos líneas, nada cortado en el borde.
2. Un cobro normal (concepto de una línea).
   **Espera:** una sola hoja, con la leyenda al pie.
3. Un nombre con caracteres fuera del español (emoji, chino).
   **Espera:** se ven como `?`; el comprobante se genera igual (fuentes base del PDF).

**Prueba automática:** `test_comprobante_pdf_parte_los_textos_largos_sin_salirse`.

## Recordatorio de un paciente borrado

**Rama:** `cc/feat-recordatorio-paciente-borrado` · **Decisión:** D-64

### Qué cambió

Antes, si se borraba la ficha de un paciente con una cita pendiente, la cita seguía en la
agenda y el recordatorio le llegaba igual al paciente. Ahora la cita sigue en la agenda,
pero el recordatorio no sale: queda en la cola como `cancelled` con `last_error`
`patient_deleted`, y no se crea alerta en pantalla.

### Qué probar

1. Cree un paciente con correo y una cita para dentro de tres días.
2. Como `admin`, `DELETE /api/v1/patients/{id}`. **Espera:** 204.
3. `GET /api/v1/notifications` (admin). **Espera:** el recordatorio sigue `pending`
   hasta 24 horas antes de la cita; cuando le toca, pasa a `cancelled` con
   `patient_deleted` y no sale ningún correo.

**Prueba automática:** `test_paciente_borrado_no_recibe_recordatorio`.

## Fase del plan con cobros

**Rama:** `cc/feat-fase-con-cobro`

### Qué cambió

Una fase propuesta del plan de tratamiento se puede eliminar, pero si ya tenía un cobro
ligado (un adelanto, por ejemplo) la base lo impedía y la API respondía 500. Ahora responde
409 `plan_item_locked` con "La fase tiene cobros registrados y no se puede eliminar.", igual
que cuando la fase está citada en una evolución firmada.

### Qué probar

1. Cree un plan con una fase propuesta (`POST /api/v1/clinical/patients/{id}/plans`).
2. Registre un cobro con `plan_item_id` de esa fase (`POST /api/v1/payments`).
3. `DELETE /api/v1/clinical/plans/{plan_id}/items/{item_id}`.
   **Espera:** 409 `plan_item_locked`; la fase sigue en el plan. Anular el cobro no cambia
   esto: el cobro anulado sigue siendo historia ligada a la fase.

**Prueba automática:** `test_fase_propuesta_con_cobro_no_se_elimina`.

## Errores 500 encontrados con datos al azar

**Rama:** `cc/feat-errores-500-fuzz`

### Qué cambió

Se generaron unas 7.000 peticiones al azar a partir del contrato de la API (`/openapi.json`,
con la herramienta Schemathesis) buscando respuestas 500. Salieron cinco casos y los cinco
quedan como errores de quien envía los datos:

| Caso | Antes | Ahora |
| --- | --- | --- |
| `GET /patients` o `GET /users` con `page` gigante (por ejemplo 2^63) | 500 | 422 `validation_error`; `page` admite hasta 100.000 |
| Texto con el carácter nulo `\u0000` en cualquier campo o búsqueda | 500 | 422 `invalid_characters`, sin devolver el texto |
| `PATCH /patients/{id}` con `status`, `patient_type`, `cedula`, nombres o fecha en `null` | 500 | 422 `required_field` |
| `POST /clinical/patients/{id}/documents` con `appointment_id` inexistente | 500 | 404 `appointment_not_found` |
| El mismo documento con la cita de otro paciente | Se guardaba ligado a esa cita | 422 `appointment_patient_mismatch` (como evoluciones e imágenes) |

Además, cuando hay un 500 de verdad, uvicorn imprime su propia traza ("Exception in ASGI
application") con sus handlers de texto plano, sin pasar por el borrado de valores de
"Logs sin datos": un correo o una cédula de un mensaje de Postgres podían quedar en el log.
Ahora esa traza sale en JSON y con los valores borrados, igual que la de la aplicación.

### Qué probar

1. `GET /api/v1/patients?page=9223372036854775808`. **Espera:** 422.
2. `PATCH /api/v1/patients/{id}` con `{"occupation": "a\u0000b"}`. **Espera:** 422
   `invalid_characters`.
3. `PATCH /api/v1/patients/{id}` con `{"status": null}`. **Espera:** 422 `required_field`.
4. Emitir un documento con un `appointment_id` inventado (404) y con la cita de otro
   paciente (422).

**Pruebas automáticas:** `test_texto_con_caracter_nulo_y_pagina_enorme_son_422`,
`test_editar_sin_cambios_no_audita_y_los_obligatorios_no_se_vacian`,
`test_documento_con_cita_inexistente_o_de_otro_paciente` y
`test_la_traza_de_uvicorn_tambien_pasa_por_redact`.

Después de corregirlos, la misma búsqueda se repitió con datos ya cargados (un paciente
con cita, odontograma, cobro y cierre de caja) y con tres roles: administrador (9.260
peticiones), odontóloga (9.155) y recepción (8.923). Ninguna dio 500 ni dejó una traza en
el log. Lo que un rol no puede hacer respondió 401 o 403.

## El stack local se prueba en CI

### Qué cambió

El paso `images` del CI solo construía las imágenes. Ahora el paso `stack` levanta el mismo
`deploy/docker-compose.local.yml` que se usa en la clínica (base, api, worker y web), corre
las migraciones, crea un administrador con una contraseña de un solo uso y comprueba la
instalación de dos formas: `deploy/verify.sh http://localhost --full` por nginx y
`backend/scripts/recorrido.py` directo contra la API. También revisa que el worker siga
corriendo. Si algo falla, el CI muestra los últimos logs de los contenedores. Los secretos
del `.env` se generan en cada corrida y no se guardan.

### Qué probar

1. En GitHub, *Actions*, abrir una corrida de `cc/dev`. **Espera:** el paso `stack` en verde,
   con "Resultado: 12 correctas, 0 con falla" en la verificación y "31 de 31 pasos bien" en el
   recorrido.
2. En tu máquina, los mismos comandos del paso (sección "Antes de probar") dan el mismo
   resultado.

## Base de datos caída

### Qué cambió

Con la base de datos apagada o reiniciándose, `/health/ready` ya respondía 503, pero el
resto de la API respondía 500 "Error interno del servidor" y dejaba dos trazas completas en
el log por cada petición. Ahora responde 503 con el código `database_unavailable`, el
mensaje "La base de datos no responde. Intente de nuevo en unos segundos." y la cabecera
`Retry-After: 5`. En el log queda un solo aviso (`database_unavailable`, con la ruta y el
tipo de error, sin traza). Un error de otro origen, como un disco lleno, sigue siendo 500.
Cuando la base vuelve, la API se recupera sola, sin reiniciarla. Cómo mostrarlo en la web
queda en D-66. El worker hace lo mismo: un aviso `worker_database_unavailable` por ciclo, sin
traza, y sigue intentando.

### Qué probar

1. Con el stack local arriba e iniciada la sesión, detener la base:
   `docker compose -f docker-compose.local.yml stop db`.
2. `GET /api/v1/patients` con el token. **Espera:** 503, `database_unavailable` y
   `Retry-After: 5`.
3. `docker compose -f docker-compose.local.yml logs api`. **Espera:** una línea
   `database_unavailable` por petición, sin "Traceback" ni "Exception in ASGI".
4. `docker compose -f docker-compose.local.yml logs worker`. **Espera:** líneas
   `worker_database_unavailable`, sin "Traceback".
5. `docker compose -f docker-compose.local.yml start db` y repetir el paso 2. **Espera:** 200.

**Pruebas automáticas:** `test_base_caida_responde_503_sin_traza`,
`test_base_que_se_apaga_o_pierde_la_conexion_es_503` y `test_error_de_disco_sigue_siendo_500`
(en `test_errors.py`), y `test_con_la_base_caida_el_worker_avisa_sin_traza`.

## Límite de tamaño de las peticiones

### Qué cambió

En local nginx ya cortaba en 25 MB, pero en la nube la API se publica sin nginx y no tenía
límite: una sola petición de 300 MB, incluso sin sesión, se cargaba entera en memoria y
subía el proceso de unos 120 MB a unos 730 MB (el plan gratuito de Render da 512 MB). Ahora
la propia API responde 413 `payload_too_large` ("La petición es demasiado grande.") antes
de leer el cuerpo si pasa de 1 MB en JSON, o de `MAX_UPLOAD_MB` más 1 MB en una subida de
imagen. Si el cuerpo llega por partes, sin tamaño declarado, corta en cuanto lo supera. Con
la misma petición de 300 MB el proceso se queda en unos 125 MB. Los valores quedan en D-67.

### Qué probar

1. Directo a la API (puerto 8001 en local):
   `head -c 2000000 /dev/zero | curl -s -X POST http://127.0.0.1:8001/api/v1/auth/login -H 'content-type: application/json' --data-binary @-`.
   **Espera:** 413 con `payload_too_large`.
2. Subir una imagen normal desde la ficha del paciente. **Espera:** se guarda como siempre.
3. Subir un archivo más grande que `MAX_UPLOAD_MB` (20 MB por defecto). **Espera:** 413.
   Por nginx el mensaje es el mismo mientras el archivo pese menos de 25 MB.

**Pruebas automáticas:** `test_body_limit.py`.

## Tiempos de espera con la base

### Qué cambió

Si la base acepta la conexión pero no contesta (red cortada a medias, Supabase reiniciando),
cada petición esperaba 60 segundos antes de fallar, y una consulta colgada no tenía límite.
Ahora la API espera 10 segundos para conectarse y 30 por consulta; pasado eso responde el
mismo 503 `database_unavailable` de la sección "Base de datos caída". Los dos valores se
cambian con `DATABASE_CONNECT_TIMEOUT_SECONDS` y `DATABASE_COMMAND_TIMEOUT_SECONDS` (D-68).
`/health/ready` ya tenía su propio límite de 3 segundos.

### Qué probar

Es difícil de reproducir a mano; lo cubren las pruebas automáticas, que levantan un puerto
que acepta la conexión y nunca contesta (503 en menos de 5 segundos en lugar de 60) y una
consulta `pg_sleep` que se corta. Antes del cambio, la misma petición tardó 60,0 segundos.

**Pruebas automáticas:** `test_db_timeouts.py`.

## Cambio de contraseña con límite de intentos

### Qué cambió

Cambiar la propia contraseña pide la actual, pero los fallos no se contaban ni quedaban en
la bitácora. Con una sesión abierta ajena (una computadora de recepción sin bloquear, por
ejemplo) se podía probar la contraseña actual sin límite y, al acertarla, cambiarla y dejar
fuera a su dueño. Ahora cada fallo queda en la bitácora como `password_change_failed` y
cuenta para el mismo bloqueo del login: tras 5 fallos en 15 minutos la cuenta se bloquea 15
minutos para entrar y para cambiar la contraseña (429 `too_many_attempts`). Un
administrador la desbloquea como siempre.

### Qué probar

1. Iniciar sesión y llamar 5 veces `POST /api/v1/auth/change-password` con una
   `current_password` incorrecta. **Espera:** 422 `wrong_current_password` las 5 veces.
2. La sexta, con la contraseña correcta. **Espera:** 429 `too_many_attempts`.
3. Cerrar sesión e intentar entrar con la contraseña correcta. **Espera:** 429.
4. En la bitácora: 5 eventos `password_change_failed` y un `login_locked`.
5. Desbloquear la cuenta como administrador. **Espera:** el login vuelve a funcionar.

**Pruebas automáticas:** `test_probar_la_contrasena_actual_tambien_bloquea`.

## Cédula escrita de otra forma

### Qué cambió

La cédula se guardaba tal como se escribía, así que "pe-12-345", "PE-12-345" o
"PE - 12 - 345" creaban tres pacientes distintos para la misma persona. Ahora se guarda sin
espacios y en mayúsculas, al crear y al editar, y la repetida responde 409
`cedula_already_exists`. Los ceros a la izquierda no se tocan (D-69).

### Qué probar

1. Crear un paciente con cédula ` pe - 12 - 345 `.
2. Esperado: la ficha muestra `PE-12-345`.
3. Crear otro paciente con cédula `PE-12-345` o `pe-12-345`.
4. Esperado: 409 `cedula_already_exists`.
5. Buscar `pe-12-345` en el listado.
6. Esperado: aparece un solo paciente.

Dos pruebas nuevas cubren las altas al mismo tiempo (dos recepcionistas guardando a la vez):
`test_seis_altas_a_la_vez_con_la_misma_cedula_dejan_una_ficha` (una entra y las demás reciben
409) y `test_altas_a_la_vez_reciben_numeros_de_expediente_distintos`. No hizo falta cambiar
código: la base ya lo impedía; ahora queda probado. `backend/tests/test_concurrent_uniques.py`
hace lo mismo con usuarios (el mismo correo con mayúsculas distintas) y consultorios (el mismo
nombre con mayúsculas distintas): entra uno y los demás reciben 409.

## Consultorios y procedimientos sin duplicados por mayúsculas

### Qué cambió

Los nombres de consultorio y los códigos de procedimiento eran únicos solo si se escribían
igual: "Sillón 1" y "sillón 1" podían existir a la vez. Ahora la base los compara sin
distinguir mayúsculas, como ya hacía con los códigos de inventario. Es la migración
`0014` (D-70).

### Qué probar

1. Correr las migraciones (`alembic upgrade head`).
2. Como administrador, crear el consultorio `Sillón 1` y después `SILLÓN 1`.
3. Esperado: el segundo responde 409 `room_name_exists`.
4. Crear el procedimiento con código `D2391` y después `d2391`.
5. Esperado: el segundo responde 409 `procedure_code_exists`.

## Fechas de noche con la hora de Panamá

### Qué cambió

La API tomaba "la fecha de hoy" en UTC. En Panamá, desde las 7 de la noche UTC ya es el
día siguiente, así que de noche un consentimiento sin fecha quedaba fechado mañana, una
fase de tratamiento terminada quedaba con fecha de fin de mañana, una fecha de nacimiento
de mañana se aceptaba y "menor de edad" se calculaba con un día de adelanto. Ahora se usa
la fecha de la clínica (`CLINIC_TIMEZONE`, por defecto `America/Panama`), y una zona
horaria mal escrita impide arrancar en lugar de fallar en cada petición.

### Qué probar

1. Después de las 7:00 PM de Panamá, crear un paciente con un consentimiento sin fecha.
2. Esperado: el consentimiento queda con la fecha de hoy en Panamá, no la de mañana.
3. A la misma hora, terminar una fase de un plan de tratamiento.
4. Esperado: la fecha de fin es la de hoy en Panamá.
5. Sin esperar a la noche, las pruebas `test_de_noche_la_fecha_es_la_de_la_clinica` y
   `test_de_noche_la_fase_terminada_lleva_la_fecha_de_la_clinica` fijan el reloj a las
   9:00 PM de Panamá.

## Permisos de todas las rutas en una prueba

### Qué cambió

Una prueba nueva recorre todas las rutas de la API (las toma del esquema OpenAPI, así que
una ruta nueva entra sola) y comprueba dos cosas: sin sesión solo responden el login, el
refresco y la configuración pública de la web; y con el rol `soporte` todo lo demás
responde 403, salvo "mi usuario", cerrar sesión, cambiar la contraseña y la lista de
odontólogos. Hoy no encontró ninguna ruta abierta.

Al escribirla apareció un error de la migración `0004`: si existía un usuario con el rol
`soporte`, bajar la base a una versión anterior fallaba. Ahora quita esas asignaciones
antes de quitar el rol.

### Qué probar

1. `uv run pytest tests/test_route_permissions.py tests/test_migrations.py`.
2. Esperado: todas pasan.
3. Con un usuario `soporte` creado, `uv run alembic downgrade 0003`.
4. Esperado: baja sin error (después, `uv run alembic upgrade head` para volver).

La misma prueba genera `docs/seguridad/matriz-de-permisos.md`: una tabla con cada operación
y si `admin`, odontólogo, recepción y `soporte` pueden usarla. Si alguien cambia un permiso
sin actualizar la tabla, CI falla. Sirve para revisar la matriz de roles de la tesis.

## Mensajes en español para rutas inexistentes

### Qué cambió

Una dirección que no existe respondía `{"error": {"code": "http_404", "message": "Not
Found"}}`, y un método equivocado "Method Not Allowed". Ahora el mensaje está en español,
como el resto; el código sigue siendo `http_404` o `http_405`.

### Qué probar

1. `curl -s http://127.0.0.1:8000/api/v1/no-existe`.
2. Esperado: código `http_404` y el mensaje "La dirección pedida no existe."

## Documentación interactiva en español

### Qué cambió

En `/docs` cada operación tenía como título el nombre de su función en inglés ("Search
Patients") y algunos grupos también estaban en inglés (`auth`, `users`, `patients`, `system`).
Ahora las 100 operaciones tienen un resumen corto en español ("Buscar pacientes") y todos los
grupos están en español (`sesion`, `usuarios`, `directorio`, `pacientes`, `sistema`). Las rutas,
los permisos y las respuestas no cambiaron. `backend/tests/test_openapi.py` falla si se agrega
una operación sin resumen en español.

### Qué probar

1. Abrir `http://127.0.0.1:8001/docs` con Docker local (nginx no publica `/docs`) o
   `http://127.0.0.1:8000/docs` con `uvicorn`.
2. **Se espera:** cada operación muestra un resumen en español y los grupos están en español.
3. Usar "Try it out" en `POST /api/v1/auth/login` con un usuario real. **Se espera:** responde
   igual que antes (200 con los tokens).

## Análisis estático de seguridad en CI

### Qué cambió

El job `dependencias` de CI corre además `bandit` (versión fija 1.9.4) sobre `backend/app` y
`backend/scripts`. Falla con un hallazgo de severidad media o alta; hoy no hay ninguno. Los 20
hallazgos bajos se revisaron y están explicados en `docs/seguridad/owasp-top10.md`.

### Qué probar

1. Desde `backend/`: `uvx bandit==1.9.4 --recursive app scripts --quiet --severity-level medium`.
2. **Se espera:** no imprime hallazgos y termina con código 0.
3. En GitHub Actions, el job `dependencias` de `cc/dev` muestra el paso "Análisis estático de
   seguridad del backend" en verde.

## Comillas y guiones del teléfono en el comprobante

### Qué cambió

El comprobante PDF usa una fuente que no tiene las comillas curvas, el guion largo ni los
puntos suspensivos que los teléfonos ponen solos. Antes salían como "?" ("O?Neil"); ahora se
cambian por su forma simple ("O'Neil", "-", "..."). Las tildes y la ñ no cambian; un carácter
de otro alfabeto sigue saliendo como "?".

### Qué probar

1. Registrar un paciente con apellido `O’Neil` escrito desde el teléfono (comilla curva) y
   cobrarle con concepto `Limpieza — 2.ª sesión`.
2. Descargar el comprobante.
3. **Se espera:** dice `O'Neil` y `Limpieza - 2.ª sesión`, sin signos de interrogación.

## Nombres de campos en español en los errores

### Qué cambió

Al dejar vacío un campo obligatorio en una edición, el mensaje decía el nombre interno del
campo: "El campo first_name no puede quedar vacío." Ahora usa su nombre en español entre
comillas: "El campo «nombre» no puede quedar vacío." El código sigue siendo `required_field`
(422). `backend/tests/test_fields.py` falla si un campo obligatorio nuevo no tiene nombre en
español.

### Qué probar

1. Editar un paciente con `PATCH /api/v1/patients/{id}` y el cuerpo `{"first_name": null}`.
2. **Se espera:** 422 con el mensaje "El campo «nombre» no puede quedar vacío."
3. Editar un producto de inventario con `{"unit_cost": null}`.
4. **Se espera:** "El campo «costo unitario» no puede quedar vacío."

## Detalle de los errores 422 en español

### Qué cambió

Cuando los datos enviados no pasan la validación, cada elemento de `details` trae `loc`,
`type` y `msg`. El `msg` venía en inglés ("Input should be a valid integer"). Ahora los
errores comunes se explican en español: campo faltante, texto muy corto o muy largo, número
fuera de rango, fecha, hora o identificador mal escrito, valor no permitido (con la lista de
valores aceptados) y campo que no se acepta. Los mensajes de las validaciones propias, como
"Hay dientes repetidos.", ya no llevan delante el texto "Value error,". Un tipo de error no
previsto conserva el mensaje original. El valor enviado nunca aparece en el mensaje; solo los
límites del esquema. `type` no cambia, así que el frontend puede seguir usándolo.

### Qué probar

1. Crear un paciente con `POST /api/v1/patients` sin `first_name`.
2. **Se espera:** 422 `validation_error` y en `details` el `msg` "Falta este campo." con
   `loc` `["body", "first_name"]`.
3. Pedir una cita con `GET /api/v1/appointments/no-es-un-id`.
4. **Se espera:** `msg` "Se esperaba un identificador válido." y el texto `no-es-un-id` no
   aparece en la respuesta.

## Periodo al revés en los movimientos de inventario

### Qué cambió

`GET /api/v1/inventory/movements?from=…&to=…` con la fecha final antes de la inicial
respondía 200 con una lista vacía. Ahora responde 422 `invalid_period`, como los demás
listados con periodo (agenda, cobros, cierres, bitácora y reportes).

### Qué probar

1. Pedir `GET /api/v1/inventory/movements?from=2026-12-12&to=2026-12-01`.
2. **Se espera:** 422 `invalid_period` con "La fecha final no puede ser anterior a la inicial."

## Búsqueda de pacientes sin guiones ni apóstrofos

### Qué cambió

La búsqueda de pacientes (`GET /api/v1/patients?q=…`) solo encontraba la cédula o el
teléfono escritos con los mismos guiones que la ficha. Ahora cada palabra también se compara
sin guiones, puntos, espacios ni apóstrofos: "8123456" encuentra la cédula "8-123-456",
"61234567" el teléfono "6123-4567" y "o'neil" a "O’Neil" (apóstrofo tipográfico). Lo que ya
se encontraba se sigue encontrando. Sirve también para fichas viejas guardadas con espacios
en la cédula (D-69). No hay migración: la comparación se hace en la consulta.

### Qué probar

1. Crear un paciente con cédula `8-777-12`, teléfono `6123-4567` y apellido `O’Neil`.
2. Buscar `877712`, `61234567` y `o'neil`.
3. **Se espera:** en los tres casos aparece ese paciente.
4. Buscar `8-777-12`.
5. **Se espera:** también aparece, como antes.

## Búsqueda de inventario sin guiones

### Qué cambió

La búsqueda de inventario (`GET /api/v1/inventory/items?q=…`) usa ahora la misma regla que
la de pacientes: cada palabra también se compara sin guiones, puntos ni otros signos. Las dos
búsquedas comparten el código (`backend/app/shared/search.py` y `search_sql.py`), y el
inventario ya no depende del módulo de pacientes para buscar.

### Qué probar

1. Crear un producto con código `ESP-5` y nombre `Espejo bucal #5`.
2. Buscar `esp5`.
3. **Se espera:** aparece el espejo. Buscar `ESP-5` también lo encuentra, como antes.

## Prueba de las capas de cada módulo

### Qué cambió

`backend/tests/test_architecture.py` comprueba en CI lo que pide ADR-0001: el dominio y los
casos de uso de cada módulo no importan SQLAlchemy, FastAPI, Pydantic ni otros frameworks,
ni la infraestructura, la API o la composición de ningún módulo; el dominio tampoco importa
casos de uso. También revisa los módulos de `app/shared/` que cargan. Hoy todo lo cumple; la
prueba falla si un cambio futuro rompe la regla.

### Qué probar

1. Desde `backend/`, `uv run pytest tests/test_architecture.py`.
2. **Se espera:** 2 pruebas correctas.

# Después del commit 94c4183 (etiqueta `pruebas-2026-12-12`)

Lo que sigue entró a `cc/dev` después del commit que se probó el 12-dic. No está en esa
etiqueta; se prueba en la siguiente ronda.

## La documentación de `/docs` muestra el formato real de los errores

### Qué cambió

`/docs` y `/openapi.json` describían los errores 422 con el formato propio de FastAPI
(`{"detail": [...]}`), pero la API siempre responde `{"error": {"code", "message",
"request_id", "details"}}`. Ahora cada operación documenta su 422 con ese formato
(`ErrorResponse`), las que piden sesión documentan también el 401, y las respuestas correctas
dicen "Respuesta correcta" en vez de "Successful Response". La API no cambia, solo su
documentación.

### Qué probar

1. Abrir `/docs`, desplegar `POST /api/v1/patients` y mirar sus respuestas.
2. **Se espera:** 201 (o 200) "Respuesta correcta", 401 "Falta la sesión o ya venció." y 422
   "Los datos enviados no son válidos." con el esquema `ErrorResponse`.
3. Al final de la página, en "Schemas", no aparece `HTTPValidationError`.

## El mismo mensaje para un periodo al revés en todos los listados

### Qué cambió

Cada módulo decía de otra forma que el periodo pedido estaba al revés. Ahora hay dos
mensajes, según el tipo de filtro, con el mismo código `invalid_period` (422):

- Con fecha y hora (agenda, cobros, cierres de caja, bitácora): "El final del periodo debe ser
  posterior al inicio."
- Con días (reportes, fechas de una fase del plan, movimientos de inventario): "La fecha
  final no puede ser anterior a la inicial."

### Qué probar

1. `GET /api/v1/payments?from=2026-12-12T10:00:00-05:00&to=2026-12-01T10:00:00-05:00`.
2. **Se espera:** 422 `invalid_period` con "El final del periodo debe ser posterior al inicio."
3. `GET /api/v1/reports/income?from=2026-12-12&to=2026-12-01`.
4. **Se espera:** 422 `invalid_period` con "La fecha final no puede ser anterior a la inicial."

## El recorrido rápido busca la cédula sin guiones

### Qué cambió

`backend/scripts/recorrido.py` tiene un paso más: busca al paciente que acaba de registrar
por su cédula sin guiones. Ahora son 32 pasos (eran 31 en el commit 94c4183). Medido en local:
la búsqueda sin signos tarda unos 70 ms por palabra con 20.000 pacientes.

### Qué probar

1. Correr el recorrido como dice "Recorrido rápido antes de probar a mano".
2. **Se espera:** "32 de 32 pasos bien", con la línea "Buscar la cédula sin guiones".

## Pruebas para reglas que no tenían una

### Qué cambió

Solo pruebas, sin cambios en la API. Ahora se comprueban cinco reglas que ya existían:

- Una evolución con una cita que aún no empieza da 409 `appointment_not_started`, y con una
  cita cancelada da 409 `invalid_transition`; en ambos casos no se guarda nada.
- Citar una fase del plan en una evolución sin cambiar su estado no la modifica.
- Una fase no acepta un procedimiento desactivado del catálogo: 404 `procedure_not_found`.
- Un cobro con la cita de otro paciente da 422 `appointment_patient_mismatch`.
- La disponibilidad de un odontólogo que no existe da 404 `dentist_not_found`, y el listado de
  cierres de caja con el periodo al revés da 422 `invalid_period`.

### Qué probar

1. Agendar una cita para mañana y, como odontólogo, firmar una evolución que la cite.
2. **Se espera:** 409 con "Solo se marca como atendida una cita que ya empezó." y la cita sigue
   confirmada.
3. Desactivar un procedimiento del catálogo y elegirlo en una fase del plan.
4. **Se espera:** 404 `procedure_not_found` y la fase no cambia.

## Género al dar el rol de odontólogo y horario de un odontólogo inexistente

### Qué cambió

Solo pruebas, sin cambios en la API:

- Al editar un usuario sin género y darle el rol de odontólogo, la API pide el género
  (422 `gender_required`) y no cambia sus roles; con el género, lo guarda.
- Guardar el horario semanal de un odontólogo que no existe da 404 `dentist_not_found`.
- La prueba de "anular y cerrar caja a la vez" falló una vez en una corrida completa en local
  y no volvió a fallar en 137 corridas. No se encontró la causa en el código. Ahora, si vuelve
  a fallar, el mensaje muestra lo que devolvió cada intento.

### Qué probar

1. En Usuarios, editar a una recepcionista sin género y marcarle también "Odontólogo".
2. **Se espera:** "Selecciona el género del médico." y los roles no cambian.

## El worker con la cola llena y ante un error inesperado

### Qué cambió

Solo una prueba, sin cambios en el worker. Comprueba que, si un lote sale lleno, el worker pide
el siguiente de inmediato sin esperar `WORKER_POLL_SECONDS`, y que un error que no es de la base
de datos queda en el log con su traza (`worker_cycle_failed`) sin detener el proceso.

### Qué probar

Nada a mano: lo cubre `tests/test_worker.py`.

## Consultar los datos de una imagen

### Qué cambió

Solo pruebas, sin cambios en la API. `GET /api/v1/images/{id}` no tenía prueba propia. Ahora se
comprueba que devuelve los mismos datos que dio la subida y que, con `AUDIT_READS=true`, tanto el
listado de imágenes como esta consulta quedan en la bitácora como lecturas de la ficha (`images`
e `image`), solo con ids.

### Qué probar

1. Con `AUDIT_READS=true`, abrir la ficha de un paciente con imágenes y una imagen.
2. **Se espera:** en la bitácora, lecturas `record_viewed` con `resource` `images`, `image` e
   `image_content`, sin el nombre del archivo.

## Todas las lecturas del expediente quedan en la bitácora

### Qué cambió

Solo una prueba, sin cambios en la API. Con `AUDIT_READS=true` ya se comprobaban la ficha, los
antecedentes, los consentimientos, el odontograma y las imágenes. Ahora también se comprueban
las otras diez consultas del expediente: planes, evoluciones y documentos (listado y uno), el
historial del odontograma y el periodontograma (vigente, historial y una versión). Cada una deja
un `record_viewed` con el nombre de la parte y su id, sin texto clínico.

### Qué probar

1. Con `AUDIT_READS=true`, como odontólogo abrir un plan, una evolución y un documento.
2. **Se espera:** en la bitácora, tres `record_viewed` con `resource` `plan`, `evolution` y
   `document` y el id de cada uno.

## Una consulta nueva de la ficha no puede quedar sin registro

### Qué cambió

Solo una prueba. `tests/test_read_audit.py` revisa el código de los routers de pacientes,
expediente e imágenes: si alguien agrega un `GET` de la ficha sin el registro de lecturas, la
prueba falla. Quedan fuera a propósito el listado y la búsqueda de pacientes y el catálogo de
procedimientos, como ya pasaba.

### Qué probar

Nada a mano: lo cubre la prueba.

## Catálogo de acciones de la bitácora

### Qué cambió

Nuevo `docs/bitacora-acciones.md`: las 55 acciones que la API guarda en la bitácora, cuándo
ocurre cada una, su `entity_type` y qué `details` lleva. Sirve para los nombres de la pantalla
de bitácora y para la tesis. `docs/integracion-frontend.md` enlaza al catálogo. La prueba
`tests/test_audit_catalog.py` falla si el código registra algo que el catálogo no nombra.

### Qué probar

1. Hacer un cobro y anularlo; luego `GET /api/v1/audit-log?entity_type=payment` como
   administrador.
2. **Se espera:** `payment_registered` y `payment_voided`, con los `details` que dice el catálogo.

## Catálogo de códigos de error

### Qué cambió

Nuevo `docs/codigos-de-error.md`: los 75 códigos de error de la API agrupados por estado HTTP,
con cuándo ocurre cada uno. `docs/integracion-frontend.md` enlaza al catálogo desde "Respuestas
de error comunes". La prueba `tests/test_error_catalog.py` falla si aparece un código que el
catálogo no nombra o si el catálogo nombra uno que ya no existe.

### Qué probar

1. Registrar dos veces un paciente con la misma cédula.
2. **Se espera:** 409 `cedula_already_exists`, como dice el catálogo.

## Catálogo de variables de entorno

### Qué cambió

Nuevo `docs/variables-de-entorno.md`: las 46 variables del backend agrupadas por tema, con su
valor por defecto, qué hace cada una, si en local se cambia desde `deploy/.env` y si aparece en
`deploy/env/.env.cloud.example`. `docs/despliegue-nube.md` enlaza a la lista. La prueba
`tests/test_env_catalog.py` falla si aparece una variable que la lista no nombra, si la lista
nombra una que ya no existe, o si cambia un valor por defecto o lo que dicen las columnas Local y
Nube sin actualizar el documento. No cambia ningún valor ni el comportamiento.

### Qué probar

1. Abrir las variables del servicio `smileos-api` en Render y compararlas con las tablas.
2. **Se espera:** cada variable de Render aparece en la lista, y las que faltan en Render se
   quedan con el valor de la columna "Por defecto". Sirve para revisar las que aún no se
   pegaron (`TRUSTED_PROXIES=*`, `WORKER_IN_API=true` y las de Supabase Storage).

## Choques reales entre transacciones de la agenda

### Qué cambió

Solo pruebas, en `tests/test_agenda.py`. Una provoca en Postgres un bloqueo mutuo de verdad:
dos transacciones agendan cada una una cita y luego otra que choca con la cita que la otra aún
no confirma. Se comprueba que Postgres aborta una, que el backend la entrega como "reintentar"
(lo que hace que agendar se repita solo y, si persiste, responda 409 `concurrent_conflict`), y que
la otra guarda sus dos citas. La otra prueba comprueba que un error distinto (un paciente que no
existe o un texto más largo que la columna) sale tal cual, sin confundirse con un choque de
horario ni con un reintento. Antes este camino solo se probaba con un sustituto. No cambia el
comportamiento.

### Qué probar

Nada a mano: el bloqueo mutuo solo se da con dos personas agendando en el mismo instante, y lo
cubre la prueba automática.

## Dos cierres de caja a la vez ya no dan error 500

### Qué cambió

Se encontró la causa del fallo ocasional de `test_anular_y_cerrar_a_la_vez_deja_el_cierre_cuadrado`
(la prueba que desde antes muestra sus resultados si falla): dos cierres de caja simultáneos
podían tomar los mismos cobros en distinto orden, Postgres abortaba uno por bloqueo mutuo y ese
cierre respondía 500 `internal_error`. El registro de Postgres lo confirmó ("deadlock detected"
entre dos `UPDATE` del cierre). Ahora cada cierre toma antes un candado de Postgres que dura su
transacción, así los cierres van de a uno; el segundo responde 409 `nothing_to_close` si ya no
quedan cobros abiertos. Lo explica la actualización del punto 4 de
`docs/adr/0011-finanzas-cobro-idempotente-y-numeracion-por-secuencia.md`. La prueba nueva
`test_dos_cierres_a_la_vez_van_de_a_uno` comprueba que el cierre en curso tiene el candado y que
otro cierre lo espera. Para un cierre normal no cambia nada.

### Qué probar

1. Con al menos un cobro abierto, mandar dos veces casi a la vez `POST /api/v1/cash-closures`
   como administrador (por ejemplo, dos pestañas de `/docs` o dos terminales con `curl`).
2. **Se espera:** uno de los dos cierres se guarda y el otro responde 409 `nothing_to_close`.
   Nunca un error 500.

## Correo de prueba que no sale

### Qué cambió

Solo una prueba, `test_correo_de_prueba_que_no_sale` en `tests/test_notifications.py`. Antes
solo se probaba el correo de prueba que sale bien o con el correo apagado. Ahora también:
si el servidor de correo no responde, el mensaje queda `failed` con `smtp_unreachable` y se
reintenta más tarde, sin alerta; si el servidor rechaza la dirección, queda `dead` con
`smtp_recipient_refused` y aparece la alerta `notification_failed` en pantalla. No cambia el
comportamiento.

### Qué probar

1. Con SMTP configurado, mandar `POST /api/v1/notifications/test-email` a una dirección que
   el servidor rechace.
2. **Se espera:** al procesarse la cola, la campana muestra una alerta de notificación
   fallida, y `GET /api/v1/notifications` muestra el mensaje `dead` con el motivo.

## Mantener activa la demo en la nube

### Qué cambió

Un flujo nuevo de GitHub Actions, `.github/workflows/keepalive.yml`. Llama a
`https://smileos-api.onrender.com/health/ready` tres veces seguidas, dos veces al día, a
las 13:17 y 01:17 UTC (8:17 AM y 8:17 PM en Panamá). El 25 de diciembre GitHub no ejecutó la
corrida de las 13:00 UTC: en horas de mucha carga retrasa o descarta corridas programadas,
sobre todo al inicio de cada hora, por eso se usa el minuto 17 y dos horarios. Al principio corría solo lunes, miércoles y viernes; el 23 de
diciembre Supabase avisó por correo que pausaría el proyecto por poca actividad, y su guía pide
unas cuantas consultas a la base cada día. Esa llamada despierta la API de Render (se duerme a los 15 minutos sin
visitas) y hace un `SELECT 1` en la base, para que Supabase no pause el proyecto (lo pausa tras
7 días sin actividad). Reintenta hasta 8 veces, 30 s entre cada una, porque la API dormida
tarda cerca de un minuto en arrancar. No usa secretos. No cambia el backend ni el frontend.

Límites de GitHub que hay que tener presentes:

- Los flujos programados corren **solo desde la rama por defecto (`main`)**. Mientras el
  archivo esté solo en `cc/dev`, el horario no corre; corre una vez cuando el archivo cambia en
  `cc/dev` o `cc/feat-keepalive` (disparador `push` limitado a ese archivo).
- GitHub **desactiva los flujos programados tras 60 días sin actividad** en el repositorio
  (commits, pull requests, etc.). Si pasa, en la pestaña Actions aparece el aviso y se reactiva
  con **Enable workflow**.

### Qué probar

1. En GitHub, pestaña **Actions** → **Mantener activa la demo en la nube**: la ejecución
   disparada por el push de este archivo.
2. **Se espera:** el paso termina en verde y muestra
   `{"status":"ok","database":"up","profile":"cloud"}`. En los logs de Render aparece la
   petición `GET /health/ready` con 200.
3. Una vez en `main`, **Run workflow** permite lanzarlo a mano; corre solo dos veces al día.
