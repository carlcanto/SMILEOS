# Códigos de error de la API

Toda respuesta de error tiene la forma `{"error": {"code", "message", "request_id", "details"?}}`.
`message` ya está en español y se puede mostrar tal cual; `code` es estable y sirve para que la
web decida qué hacer (por ejemplo, marcar un campo o recargar los datos). `request_id` también
va en el encabezado `X-Request-ID` y en el log del servidor, así que basta para ubicar un fallo.
Ningún mensaje repite el valor enviado ni datos de pacientes.

Esta tabla agrupa los códigos por estado HTTP. Un mismo código puede tener varios mensajes según
el caso (por ejemplo `invalid_period`).

## 401 Sin sesión

| `code` | Cuándo ocurre |
| --- | --- |
| `not_authenticated` | La petición no trae token de acceso |
| `invalid_token` | El token venció, fue revocado o no es válido; la web renueva la sesión una vez |
| `invalid_credentials` | Correo o contraseña incorrectos al iniciar sesión, o cuenta desactivada |

## 403 Sin permiso

| `code` | Cuándo ocurre |
| --- | --- |
| `forbidden` | El rol de la cuenta no permite la acción (por ejemplo, recepción firmando una evolución o soporte viendo pacientes) |

## 404 No existe

| `code` | Cuándo ocurre |
| --- | --- |
| `patient_not_found` | No hay paciente con ese id, o su ficha está borrada (un administrador la ve con `include_deleted=true`) |
| `user_not_found` | No hay usuario con ese id |
| `dentist_not_found` | El id no es de un odontólogo activo |
| `room_not_found` | No hay consultorio con ese id |
| `appointment_not_found` | No hay cita con ese id |
| `procedure_not_found` | No hay procedimiento con ese id, o está desactivado y se quiere usar en una fase |
| `plan_not_found` | No hay plan de tratamiento con ese id |
| `plan_item_not_found` | La fase no existe, no es de ese plan o no es de ese paciente |
| `evolution_not_found` | No hay evolución con ese id |
| `document_not_found` | No hay documento clínico con ese id |
| `chart_not_found` | No hay versión de odontograma o periodontograma con ese id |
| `image_not_found` | No hay imagen con ese id, o está borrada |
| `stored_file_missing` | La imagen existe en la base pero su archivo ya no está en el almacenamiento |
| `payment_not_found` | No hay cobro con ese id |
| `cash_closure_not_found` | No hay cierre de caja con ese id |
| `alert_not_found` | No hay alerta con ese id |
| `notification_not_found` | No hay mensaje con ese id en la cola de notificaciones |
| `inventory_item_not_found` | No hay producto con ese id |

## 409 Choca con el estado actual

| `code` | Cuándo ocurre |
| --- | --- |
| `concurrent_conflict` | Otra persona cambió lo mismo a la vez; recargar los datos y reintentar |
| `email_already_exists` | Ya hay un usuario con ese correo (sin importar mayúsculas) |
| `last_admin` | Se quitaría el último administrador activo |
| `self_deactivation` | Un administrador intenta desactivar su propia cuenta |
| `self_password_reset` | Un administrador intenta asignarse contraseña desde la gestión de usuarios |
| `cedula_already_exists` | Ya hay un paciente con esa cédula |
| `room_name_exists` | Ya hay un consultorio con ese nombre |
| `dentist_busy` | El odontólogo ya tiene una cita que se cruza con ese horario |
| `room_busy` | El consultorio ya está ocupado en ese horario |
| `patient_busy` | El paciente ya tiene otra cita que se cruza con ese horario |
| `appointment_closed` | Se quiere editar o reprogramar una cita que ya no está pendiente ni confirmada |
| `already_rescheduled` | La cita ya se reprogramó antes |
| `invalid_transition` | La cita no puede pasar al estado pedido desde el actual |
| `appointment_not_started` | Se quiere marcar como atendida o no asistida una cita que aún no empieza |
| `procedure_code_exists` | Ya hay un procedimiento con ese código |
| `plan_item_locked` | La fase no se puede quitar: no está en estado propuesto, tiene cobros o está citada en una evolución |
| `evolution_already_recorded` | La cita ya tiene su evolución firmada; se agrega una adenda |
| `document_already_voided` | El documento clínico ya está anulado |
| `payment_already_voided` | El cobro ya está anulado |
| `payment_closed` | El cobro ya entró en un cierre de caja y no se puede anular |
| `nothing_to_close` | No hay cobros pendientes para un cierre de caja |
| `email_not_configured` | Se pide un correo de prueba sin `SMTP_HOST` y `SMTP_FROM` configurados |
| `notification_not_retryable` | Solo se reintentan mensajes fallidos o muertos |
| `sku_taken` | Ya hay un producto activo con ese código |
| `inventory_item_archived` | El producto está retirado |
| `insufficient_stock` | La salida supera las existencias |

## 413 y 415 Archivos

| `code` | Cuándo ocurre |
| --- | --- |
| `payload_too_large` | El cuerpo de la petición supera el límite (`MAX_UPLOAD_MB` más un margen) |
| `file_too_large` | La imagen supera `MAX_UPLOAD_MB` |
| `unsupported_file_type` | El archivo no es JPEG, PNG, WebP, TIFF ni DICOM (se revisa el contenido, no la extensión) |

## 422 Datos no válidos

| `code` | Cuándo ocurre |
| --- | --- |
| `validation_error` | El cuerpo o los parámetros no cumplen el formato; `details` trae `loc`, `type` y `msg` en español por cada campo |
| `required_field` | Falta un dato obligatorio o quedó vacío (también un motivo "Otro" sin describir o una cancelación sin motivo) |
| `invalid_characters` | Un texto trae caracteres que la base no acepta (por ejemplo, el carácter nulo) |
| `invalid_period` | El periodo está al revés, es demasiado largo o la cita no va en pasos de cinco minutos |
| `weak_password` | La contraseña no cumple la política (largo, igual al correo, igual a la actual) |
| `wrong_current_password` | La contraseña actual no es correcta al cambiarla |
| `gender_required` | Se crea un odontólogo, o se da ese rol, sin género |
| `invalid_birth_date` | La fecha de nacimiento es futura |
| `invalid_consent_date` | La fecha del consentimiento es futura |
| `appointment_in_past` | Se agenda en una hora que ya pasó |
| `appointment_patient_mismatch` | La cita indicada es de otro paciente |
| `invalid_reasons` | Un motivo de la cita está repetido |
| `invalid_schedule` | Un bloque del horario está al revés, se solapa con otro o tiene un día fuera de 0 a 6 |
| `invalid_status` | Una cita nueva solo puede quedar pendiente o confirmada |
| `invalid_teeth` | Hay dientes repetidos o fuera de la notación FDI |
| `empty_file` | El archivo subido está vacío |
| `idempotency_key_reused` | La misma `Idempotency-Key` se usó para un cobro distinto |
| `plan_item_patient_mismatch` | La fase del plan indicada en el cobro es de otro paciente |
| `invalid_movement` | Un movimiento de inventario tiene fecha futura o cantidad no válida, es un ajuste que no cambia nada o es una existencia inicial fuera del alta del producto |
| `invalid_cursor` | El cursor de la página de la bitácora no es válido |

## 429, 500 y 503

| `code` | Cuándo ocurre |
| --- | --- |
| `too_many_attempts` | Demasiados intentos fallidos de inicio de sesión o de cambio de contraseña; el mensaje dice cuántos minutos esperar |
| `internal_error` | Un error no previsto; el detalle queda en el log con el `request_id` |
| `database_unavailable` | La base de datos no responde (por ejemplo, Supabase pausado); va con `Retry-After: 5` (D-66) |
| `storage_unavailable` | El almacenamiento de imágenes no responde |

Otros estados que FastAPI responde por su cuenta llevan `code` `http_<estado>`, por ejemplo
`http_404` para una ruta que no existe o `http_405` para un método no permitido.

`tests/test_error_catalog.py` falla si el código tiene un código de error que esta tabla no
nombra.
