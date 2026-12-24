# ADR-0008 — La agenda impide los solapes en la base y escribe el recordatorio en la misma transacción

- Estado: propuesta [POR CONFIRMAR] (2026-12-12)

## Contexto

Dos recepcionistas pueden intentar dar la misma hora del mismo odontólogo al mismo tiempo.
Si el código pregunta "¿está libre?" y luego inserta, las dos peticiones pasan la pregunta
antes de que cualquiera inserte. Además, cada cita necesita su recordatorio (ADR-0003), y
no debe existir una cita sin recordatorio ni un recordatorio sin cita.

## Decisión

1. **Exclusión en la base.** La tabla `appointments` tiene tres restricciones
   `EXCLUDE USING gist` (extensión `btree_gist`) sobre `tstzrange(starts_at, ends_at, '[)')`:
   por odontólogo, por consultorio (si la cita tiene) y por paciente. Solo cuentan las citas
   `pendiente` y `confirmada`; una cancelada, reprogramada, atendida o no asistida libera el
   horario. El intervalo es semiabierto: una cita puede empezar cuando termina otra.
2. **Errores claros.** El repositorio traduce cada restricción a un código de negocio
   (`dentist_busy`, `room_busy`, `patient_busy`, 409). Con inserciones simultáneas la base
   puede abortar una transacción por bloqueo mutuo en vez de informar el solape; el caso de
   uso la repite (hasta tres veces) y en el segundo intento la base ya informa el solape real.
3. **Recordatorio en la misma transacción.** Crear, mover o reprogramar una cita escribe una
   fila `appointment_reminder` en `notification_outbox`; cancelar, mover o cerrar la cita
   marca como `cancelled` los recordatorios aún no enviados. La fila guarda solo el
   identificador de la cita: el worker (S7) arma el mensaje con los datos vigentes.
4. **Odontólogos = usuarios** con el rol `odontologo`. La agenda no copia sus datos.
5. **Reprogramar** deja la cita original como `reprogramada` y crea una nueva enlazada
   (`rescheduled_from_id`, único): queda la historia de cada cambio.
6. **Horario semanal** (`dentist_schedules`) por bloques; alimenta `/availability` en la
   zona horaria de la clínica (`CLINIC_TIMEZONE`, por defecto `America/Panama`). No impide
   agendar fuera de él (urgencias).

## Consecuencias

- La garantía no depende del código: vale también para scripts o accesos directos a la base.
- Se agrega el estado `cancelled` a la cola (ADR-0003 tenía `pending`, `sent`, `failed`, `dead`).
- Supabase debe tener `btree_gist` (es una extensión estándar; se verifica al desplegar).
- Alembic no compara restricciones de exclusión: se crean con SQL en la migración 0007 y sus
  nombres viven en `agenda/infrastructure/orm.py`.
