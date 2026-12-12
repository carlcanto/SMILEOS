# Decisiones abiertas

Cada punto marcado **[POR CONFIRMAR]** durante el desarrollo: qué falta decidir, quién lo
decide, el valor provisional con el que se siguió y dónde está el detalle. Documento
acumulativo; vive solo en `cc/dev` y nunca llega a `main` (NORMAS.md). Cuando un punto se
decide, se marca **Resuelto** con la fecha y la decisión, y el código o el ADR se ajustan.

| Id | Qué falta decidir | Quién decide | Valor provisional | Detalle |
| --- | --- | --- | --- | --- |
| D-01 | Cómo excluir `dev-notas/` del pull request a `main` | Carlos | Rama de release con `git rm -r dev-notas` y `merge -s ours` de vuelta a `cc/dev` | `guia-de-pruebas.md`, sección "Cómo preparar el pull request" |
| D-02 | Qué roles ven y editan la ficha del paciente | Carlos y la doctora | `admin`, `odontologo` y `recepcion` leen, registran y editan ficha, antecedentes y consentimientos; `soporte` no entra; solo `admin` borra y restaura | ADR-0007; `backend/app/modules/patients/api/router.py` |
| D-03 | Valores de los catálogos de la ficha (sexo, estado civil, condiciones) en la API | Virgilio | La API usa códigos sin tildes (`femenino`, `union_libre`, `hipertension`...); el frontend traduce a sus etiquetas ("Unión libre", "Hipertensión arterial") | `backend/app/modules/patients/domain/entities.py` |
| D-04 | Los "Sí/No" de antecedentes | Virgilio | Booleanos: `true` = Sí, `false` = No, `null` = no se preguntó | `HistoryIn` en `patients/api/schemas.py` |
| D-05 | Foto del paciente y documentos adjuntos del formulario | Carlos | No se guardan en S2; llegan con S5 (almacenamiento de archivos) | Guía de pruebas, S2 |
| D-06 | ¿Se audita cada consulta de una ficha (quién vio qué)? | Carlos y la doctora | No en S2: solo se auditan las escrituras. Se revisa en S8 | ADR-0007 |
| D-07 | Código del paciente | Virgilio | El frontend usa la cédula como código; la API agrega además `record_number` (número de expediente correlativo) | ADR-0007 |
| D-08 | ¿Exigir la autorización del tutor para registrar a un menor? | La doctora | No se exige; la ficha devuelve `is_minor` para que el frontend lo avise | `PatientDetailOut` |
| D-09 | Estados de la cita | Virgilio | `pendiente`, `confirmada`, `atendida`, `no_asistio`, `cancelada`, `reprogramada`. El frontend ya usa `confirmada`, `cancelada`, `reprogramada` y `atendida`; se agregan `pendiente` (sin confirmar) y `no_asistio`. Solo `pendiente` y `confirmada` ocupan el horario | ADR-0008; `agenda/domain/entities.py` |
| D-10 | ¿`btree_gist` está disponible en Supabase? | Carlos | Se asume que sí (es una extensión estándar de Postgres y Supabase la lista); la migración 0007 la crea con `CREATE EXTENSION IF NOT EXISTS`. Verificar al desplegar | ADR-0008 |
| D-11 | Odontólogos: ¿tabla propia o usuarios? | Carlos | Usuarios con el rol `odontologo` (el mismo directorio que ya usa el frontend); no hay tabla `dentists` | ADR-0008 |
| D-12 | ¿Cuánto antes sale el recordatorio? | La doctora | 24 horas antes; si la cita es en menos de 24 horas, de inmediato | `REMINDER_LEAD` en `agenda/application/use_cases.py` |
| D-13 | ¿Se puede agendar fuera del horario del odontólogo? | La doctora | Sí: el horario solo alimenta la disponibilidad (`/availability`); no bloquea. Así se pueden atender urgencias | Guía de pruebas, S3 |
| D-14 | ¿Quién define consultorios y horarios? | Carlos y la doctora | Solo `admin`; todo el personal clínico los consulta | `agenda/api/router.py` |
| D-15 | Motivos de la cita | Virgilio | Texto libre (hasta 10 motivos de 60 caracteres); "Otro" exige `other_reason`. Las tarifas estimadas del frontend no se guardan: el cobro llega en S6 | `CreateAppointmentRequest` |
| D-16 | ¿Marcar atendida o no asistida antes de la hora? | La doctora | No: solo cuando la cita ya empezó | `ChangeAppointmentStatus` |
| D-17 | Estado `cancelled` en la cola, además de los cuatro de ADR-0003 | Carlos | Se agrega para los recordatorios de citas canceladas o movidas; el worker (S7) no los envía | ADR-0008 |
