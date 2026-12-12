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
| D-18 | Permisos del expediente | Carlos y la doctora | Evoluciones, documentos, odontograma y periodontograma: solo `odontologo` y `admin`. Planes y catálogo: los ve también `recepcion` (para cotizar), pero no los modifica. El catálogo lo administra solo `admin` | `clinical/api/router.py` |
| D-19 | Formato del odontograma que envía el frontend | Virgilio | JSON por diente: `{"tooth": 26, "findings": [...], "surfaces": {"O": "caries"}}`, con listas cerradas de hallazgos y condiciones (ver guía S4). El frontend hoy guarda HTML | ADR-0009; `clinical/api/charts.py` |
| D-20 | Lista de hallazgos y condiciones de superficie del odontograma | La doctora | 14 hallazgos por diente y 9 condiciones por superficie (ver `ToothFinding` y `SurfaceCondition`) | `clinical/api/charts.py` |
| D-21 | Orden de los seis sitios del periodontograma | La doctora | Vestibular distal, medio, mesial; luego lingual o palatino distal, medio, mesial. Margen gingival en mm, negativo si hay recesión | `PerioTooth` |
| D-22 | ¿La firma de la evolución es solo el nombre escrito? | Carlos y la doctora | Sí: nombre de quien firma + `confirmed: true` + usuario autenticado + fecha del servidor. No hay firma digital con certificado | ADR-0009 |
| D-23 | ¿Se puede firmar una evolución sin cita? | La doctora | Sí (urgencias o notas sueltas); con cita, la cita queda atendida | `RecordEvolution` |
| D-24 | Plantillas de los documentos clínicos (membrete, formato de receta) | La doctora y Virgilio | La API guarda título y texto; el formato de impresión lo arma el frontend | Guía de pruebas, S4 |
| D-25 | Quién sube, ve y borra imágenes | Carlos y la doctora | `admin`, `odontologo` y `recepcion` suben y ven (recepción suele recibir lo que exporta el equipo); solo `admin` borra, con motivo | `imaging/api/router.py` |
| D-26 | Tipos de imagen del catálogo | La doctora | Periapical, bitewing, panorámica, cefalométrica, oclusal, tomografía, foto intraoral, foto extraoral y otro | `ImageKind` en `imaging/domain/entities.py` |
| D-27 | Tamaño máximo y formatos | Carlos | 20 MB (`MAX_UPLOAD_MB`); JPEG, PNG, WebP, TIFF y DICOM. PDF no | ADR-0010 |
| D-28 | ¿Borrar también el archivo cuando se borra una imagen? | La doctora | No: borrado lógico; el archivo se conserva como historia clínica | ADR-0010 |
| D-29 | Variables de Supabase Storage en Render | Carlos | `SUPABASE_URL` y `SUPABASE_SERVICE_ROLE_KEY` (y opcionales `STORAGE_BUCKET`, `MAX_UPLOAD_MB`). Sin ellas la API arranca y las imágenes responden 503 | `deploy/env/.env.cloud.example` |
| D-30 | ¿El comprobante debe ser factura fiscal (DGI, factura electrónica)? | Carlos y la doctora | No: recibo interno numerado que dice "No es una factura fiscal"; encabezado con `CLINIC_NAME`, `CLINIC_TAX_ID`, `CLINIC_ADDRESS` y `CLINIC_PHONE` | ADR-0011, `finance/infrastructure/receipt_pdf.py` |
| D-31 | Formas de pago | La doctora | Efectivo, tarjeta de crédito, tarjeta de débito, transferencia, Yappy, cheque y otro | `PaymentMethod` en `finance/domain/entities.py` |
| D-32 | Moneda y formato | Carlos | Balboa/dólar, sin impuestos (ITBMS no se calcula); se imprime `B/. 1,234.50` | `receipt_pdf.money` |
| D-33 | Cómo se calcula el saldo del paciente | La doctora | Lo realizado (elementos del plan en `completado`) menos lo pagado; se informa también lo aprobado. Saldo negativo = saldo a favor | `GET /patients/{id}/account` |
| D-34 | Quién cobra, quién anula y quién cierra caja | Carlos y la doctora | Cobran y consultan admin, odontólogo y recepción; cierran caja recepción y admin; anula solo admin y solo antes del cierre | `finance/api/router.py` |
| D-35 | ¿Se admiten saltos en la numeración? | Carlos | Sí: la secuencia garantiza números únicos, pero un intento fallido consume un número. Si la clínica exige numeración sin saltos, cambiar a un contador con bloqueo | ADR-0011 |
| D-36 | ¿Una caja para toda la clínica o una por usuario? | La doctora | Una sola caja: el cierre toma todos los cobros abiertos | ADR-0011 |
| D-37 | ¿Se envía correo a todo paciente con dirección, o solo con consentimiento? | Carlos y la doctora | Se envía si la ficha tiene correo; no hay casilla de consentimiento para recordatorios | ADR-0012; `notifications/application/processor.py` |
| D-38 | ¿Recordatorios por WhatsApp o SMS? | Carlos | No en S7: correo y alerta en pantalla. WhatsApp exige cuenta de empresa de Meta o un proveedor de pago | ADR-0012 |
| D-39 | ¿Cuántos reintentos antes de dar un correo por perdido? | Carlos | 20 intentos, espera de 30 s que se duplica hasta 30 min (unas 8 horas en total) | `NOTIFICATION_MAX_ATTEMPTS`; ADR-0012 |
| D-40 | ¿Quién procesa la cola en la nube? | Carlos | La propia API con `WORKER_IN_API=true` (Render Free no ofrece worker aparte) | ADR-0012; `app/main.py` |
| D-41 | ¿Quién ve las alertas y la cola? | Carlos y la doctora | Alertas: `admin`, `odontologo` y `recepcion` (las de todos). Cola, reintento y correo de prueba: solo `admin` | `notifications/api/router.py` |
| D-42 | Remitente y texto del correo de recordatorio | La doctora | Remitente `SMTP_FROM`; asunto "Recordatorio de su cita en {clínica}"; texto con día, hora de Panamá, odontólogo y teléfono de la clínica | `reminder_text` en `processor.py` |
| D-43 | ¿Quién consulta la bitácora? | Carlos | Solo `admin`; cada consulta queda registrada (`audit_log_viewed`, con los nombres de los filtros) | ADR-0013; `audit/api/router.py` |
| D-44 | ¿Quién ve los reportes? | Carlos y la doctora | Citas y pacientes: `admin` y `odontologo`. Ingresos: solo `admin` | `reports/api/router.py` |
| D-45 | Cómo se cuentan los indicadores | La doctora y la asesora | El total de citas no cuenta las reprogramadas; inasistencia = no asistió ÷ (atendidas + no asistió); ingresos sin anulados y por fecha de cobro | ADR-0013 |
| D-46 | Permisos del inventario | Carlos y la doctora | Todo el personal clínico ve y registra entradas, salidas y ajustes; `admin` y `recepcion` crean y editan productos; solo `admin` los retira | `inventory/api/router.py` |
| D-47 | Alcance del inventario (pendiente del documento de la tesis) | La clínica | Productos con código, categoría, unidad, mínimo, costo, proveedor, lote y vencimiento; movimientos manuales. No descuenta insumos al atender una cita ni hace órdenes de compra. "Por vencer" = 90 días, como el frontend | ADR-0013; guía S8 |
| D-48 | ¿Un producto con varios lotes y vencimientos? | La doctora | Un lote y un vencimiento por producto (como el frontend); si hay dos lotes, se registran como dos productos | `inventory/domain/entities.py` |
| D-49 | Valores del límite de intentos de login | Carlos | La cuenta se bloquea 15 minutos tras 5 fallos en 15 minutos; una IP, tras 30 fallos. nginx además permite 10 intentos por minuto por IP (ráfaga de 10). Todo configurable por variables `LOGIN_*` | ADR-0014; `identity/application/auth.py` |
| D-50 | ¿De qué proxies se cree `X-Forwarded-For`? | Carlos | Local: redes privadas de Docker (`172.16.0.0/12,192.168.0.0/16,10.0.0.0/8`); nginx reemplaza la cabecera. Render: `*`, porque solo se llega por su proxy; ahí la IP se toma de la cabecera que arma Render | ADR-0014; `TRUSTED_PROXIES` |
| D-51 | Frecuencia, cantidad y destino de los respaldos | Carlos y la clínica | Diario a las 22:00 (cron sugerido), 14 copias en `deploy/respaldos/archivos`, sin cifrar y con permisos solo del dueño. Falta acordar una copia fuera del equipo (disco externo o nube) | ADR-0014; `deploy/respaldos/respaldar.sh` |
| D-52 | ¿Segundo factor (2FA) o restablecer la contraseña por correo? | Carlos y la doctora | No. Un administrador fija una contraseña nueva (`POST /users/{id}/reset-password`), que cierra las sesiones y quita el bloqueo | `docs/seguridad/owasp-top10.md`, A07 |
| D-53 | ¿`/docs` público en la nube? | Carlos y Virgilio | Encendido (`API_DOCS=true`): el frontend lo usa como contrato y la guía de despliegue lo usa para comprobar. Con datos reales conviene apagarlo | `docs/seguridad/owasp-top10.md`, A05 |
| D-54 | HTTPS en la red de la clínica | Carlos y la clínica | Sigue en HTTP (nginx en el puerto 80). La API ya envía HSTS si recibe HTTPS | `docs/seguridad/owasp-top10.md`, A02 |
| D-55 | Análisis con OWASP ZAP | Carlos | Script listo (`deploy/zap-baseline.sh`), no corrido: esta máquina no tiene Docker. Correrlo contra la instalación de prueba y guardar el informe | Guía S9 |
| D-56 | Política de seguridad de contenido (CSP) para la web | Virgilio | Sin CSP en la web: depende de cómo carga sus scripts y el odontograma. La API sí la tiene | `docs/seguridad/owasp-top10.md`, A05 |
| D-57 | Revisión automática de dependencias vulnerables | Carlos | No configurada; proponer `pip-audit`/`npm audit` en CI o Dependabot | `docs/seguridad/owasp-top10.md`, A06 |
| D-58 | ¿Avisar cuando hay bloqueos de login repetidos? | Carlos y la doctora | No hay aviso; se consultan en la bitácora (`action=login_locked`) | `docs/seguridad/owasp-top10.md`, A09 |
| D-59 | Volumen real para la prueba de carga | La clínica | Supuesto: 2.000 pacientes, 10 personas a la vez, p95 menor a 500 ms. Medido en una máquina de 4 núcleos: p95 de 13 ms con 10 personas y de 475 ms con 50 | ADR-0014; guía S9 |
| D-60 | ¿La contraseña fijada por un administrador se debe cambiar al entrar? | Carlos | No se obliga; se recomienda que la persona la cambie con "cambiar contraseña" | `ResetPassword` |
| D-61 | Mensaje de la web cuando el login está bloqueado | Virgilio | La API y nginx responden 429 con `error.code` `too_many_attempts` y un mensaje en español; hoy `LoginPage.vue` muestra "No se pudo iniciar sesión. Intente de nuevo." para todo lo que no sea `invalid_credentials`. Propuesta: mostrar `error.message` cuando el código sea `too_many_attempts` | Guía S9; `frontend/src/pages/LoginPage.vue` |
