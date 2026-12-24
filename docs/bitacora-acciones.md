# Acciones de la bitácora de auditoría

Cada fila de `audit_log` lleva una `action`, el tipo y el id de lo que se tocó (`entity_type`,
`entity_id`), quién lo hizo, cuándo, desde qué IP, el id de la petición y unos `details`. Esta
tabla sirve para poner nombres legibles en la pantalla de bitácora y para la sección de
auditoría de la tesis. Se consulta con `GET /api/v1/audit-log` (solo administrador), filtrando
por `action`, `entity_type`, `entity_id`, usuario y periodo.

Los `details` guardan solo ids, códigos, cantidades y nombres de campos. Nunca guardan
contraseñas, tokens, montos, textos clínicos, nombres ni cédulas (NORMAS, ADR-0007).

## Sesión y usuarios

| Acción | Cuándo ocurre | `entity_type` | `details` |
| --- | --- | --- | --- |
| `login_success` | Un usuario inicia sesión | `user` | — |
| `login_failed` | Un intento de inicio de sesión falla | `user` | `reason` |
| `login_locked` | Demasiados intentos fallidos bloquean una cuenta o una IP | `user` o `ip` | `scope`, `minutes` |
| `login_unlocked` | El administrador desbloquea una cuenta | `user` | — |
| `logout` | Un usuario cierra sesión | `user` | — |
| `refresh_reuse_detected` | Se reutiliza un token de refresco ya usado; se cierran todas las sesiones del usuario | `user` | — |
| `password_changed` | Un usuario cambia su propia contraseña | `user` | — |
| `password_change_failed` | Falla el cambio de la propia contraseña | `user` | `reason` |
| `password_reset` | El administrador asigna una contraseña nueva a otro usuario | `user` | — |
| `user_created` | Se crea un usuario (desde la web, la consola o el primer arranque) | `user` | `roles`, `via` |
| `user_updated` | Se edita nombre, género o roles de un usuario | `user` | `changed`, `roles` |
| `user_activated` | Se reactiva un usuario | `user` | — |
| `user_deactivated` | Se desactiva un usuario; se cierran sus sesiones | `user` | — |

## Pacientes

| Acción | Cuándo ocurre | `entity_type` | `details` |
| --- | --- | --- | --- |
| `patient_created` | Se registra un paciente | `patient` | `consents`, `with_history` |
| `patient_updated` | Se editan datos del paciente | `patient` | `changed` |
| `patient_history_updated` | Se actualizan los antecedentes médicos | `patient` | `changed` |
| `patient_consent_recorded` | Se registra un consentimiento | `patient` | `consents` |
| `patient_deleted` | Se borra la ficha (borrado lógico) | `patient` | — |
| `patient_restored` | Se recupera una ficha borrada | `patient` | — |
| `record_viewed` | Con `AUDIT_READS=true`, alguien consulta una parte de la ficha (D-06) | `patient` | `resource`, `record_id` |

Valores de `resource` en `record_viewed`: `patient`, `history`, `consents`, `plans`, `plan`,
`evolutions`, `evolution`, `documents`, `document`, `odontogram`, `odontogram_history`,
`periodontogram`, `periodontogram_history`, `images`, `image` e `image_content`. `record_id` va
cuando se consulta un elemento concreto (un plan, una evolución, una imagen, una versión).

## Agenda

| Acción | Cuándo ocurre | `entity_type` | `details` |
| --- | --- | --- | --- |
| `room_created` | Se crea un consultorio | `room` | — |
| `room_updated` | Se edita o desactiva un consultorio | `room` | `fields` |
| `dentist_schedule_set` | Se guarda el horario semanal de un odontólogo | `user` | `blocks` (cantidad) |
| `appointment_created` | Se agenda una cita | `appointment` | `status` |
| `appointment_updated` | Se editan hora, odontólogo, consultorio o textos de una cita | `appointment` | `fields` |
| `appointment_status_changed` | Una cita cambia de estado (confirmada, cancelada, atendida…) | `appointment` | `from`, `to` |
| `appointment_rescheduled` | Una cita se reprograma; queda enlazada con la nueva | `appointment` | `new_appointment_id` |

## Expediente clínico

| Acción | Cuándo ocurre | `entity_type` | `details` |
| --- | --- | --- | --- |
| `procedure_created` | Se agrega un procedimiento al catálogo | `procedure` | — |
| `procedure_updated` | Se edita o desactiva un procedimiento | `procedure` | `fields` |
| `treatment_plan_created` | Se crea un plan de tratamiento | `treatment_plan` | `patient_id`, `items` |
| `treatment_plan_updated` | Se edita el título o las notas del plan | `treatment_plan` | `fields` |
| `treatment_plan_item_added` | Se agrega una fase al plan | `treatment_plan` | `item_id` |
| `treatment_plan_item_updated` | Se edita una fase o cambia su estado | `treatment_plan` | `item_id`, `fields` |
| `treatment_plan_item_deleted` | Se quita una fase propuesta | `treatment_plan` | `item_id` |
| `evolution_signed` | El odontólogo firma una evolución | `evolution` | `patient_id`, `appointment_id` |
| `evolution_addendum_added` | Se agrega una adenda a una evolución firmada | `evolution` | `addendum_id` |
| `clinical_document_issued` | Se emite un documento clínico (receta, referencia, incapacidad, consentimiento o constancia) | `clinical_document` | `patient_id`, `type` |
| `clinical_document_voided` | Se anula un documento clínico | `clinical_document` | — |
| `odontogram_recorded` | Se guarda una versión nueva del odontograma | `odontogram` | `patient_id` |
| `periodontogram_recorded` | Se guarda una versión nueva del periodontograma | `periodontogram` | `patient_id` |

## Imágenes

| Acción | Cuándo ocurre | `entity_type` | `details` |
| --- | --- | --- | --- |
| `image_uploaded` | Se sube una imagen o radiografía | `image` | `patient_id`, `kind`, `content_type`, `size_bytes` |
| `image_updated` | Se edita el tipo, la fecha, los dientes o las notas de una imagen | `image` | `fields` |
| `image_deleted` | El administrador borra una imagen (con motivo) | `image` | `patient_id` |

## Finanzas

| Acción | Cuándo ocurre | `entity_type` | `details` |
| --- | --- | --- | --- |
| `payment_registered` | Se registra un cobro | `payment` | `patient_id`, `receipt_number`, `method` |
| `payment_voided` | Se anula un cobro | `payment` | `receipt_number` |
| `cash_closed` | Se hace un cierre de caja | `cash_closure` | `payments_count`, `voided_count` |

## Notificaciones

| Acción | Cuándo ocurre | `entity_type` | `details` |
| --- | --- | --- | --- |
| `notification_sent` | El worker entrega un aviso | `notification` | `kind` |
| `notification_dead` | Un aviso se da por perdido: agotó sus intentos o no se puede enviar | `notification` | `kind`, `attempts`, `error` |
| `notification_requeued` | El administrador vuelve a encolar un aviso | `notification` | `kind`, `previous_status` |
| `test_email_requested` | El administrador pide un correo de prueba | `notification` | — |

## Inventario

| Acción | Cuándo ocurre | `entity_type` | `details` |
| --- | --- | --- | --- |
| `inventory_item_created` | Se crea un producto | `inventory_item` | — |
| `inventory_item_updated` | Se edita un producto | `inventory_item` | `fields` |
| `inventory_item_archived` | Se retira un producto | `inventory_item` | — |
| `inventory_movement_recorded` | Se registra una entrada, salida o ajuste | `inventory_item` | `movement_id`, `kind` |

## Bitácora

| Acción | Cuándo ocurre | `entity_type` | `details` |
| --- | --- | --- | --- |
| `audit_log_viewed` | El administrador consulta la bitácora | — | `filters`, `page` |

`tests/test_audit_catalog.py` falla si el código registra una acción, un `entity_type` o un
`resource` que no aparece en este documento.
