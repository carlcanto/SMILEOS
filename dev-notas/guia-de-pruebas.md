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
