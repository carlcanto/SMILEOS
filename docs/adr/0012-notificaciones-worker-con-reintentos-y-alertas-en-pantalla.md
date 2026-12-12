# ADR-0012 — Notificaciones: worker con reintentos, correo SMTP y alertas en pantalla

- Estado: propuesta [POR CONFIRMAR] (2026-12-12)

## Contexto

La agenda (S3) deja un recordatorio en la cola `notification_outbox` en la misma
transacción que crea o mueve la cita (ADR-0003, ADR-0008). Falta quien lo entregue. En la
clínica el internet puede caerse: un correo que no sale no puede perderse ni bloquear la
cola, y el personal tiene que enterarse aunque el paciente no tenga correo. En la nube
(Render Free) no hay un proceso worker aparte.

## Decisión

1. **Un mensaje, una transacción.** El worker toma el siguiente mensaje vencido con
   `SELECT ... FOR UPDATE SKIP LOCKED`, lo entrega y lo marca antes de confirmar. Varios
   workers (o la API y el worker) pueden correr a la vez sin enviar dos veces el mismo
   mensaje.
2. **Dos canales.** La alerta **en pantalla** (`staff_alerts`) sale siempre; el **correo**
   solo si el paciente tiene dirección y hay SMTP configurado [POR CONFIRMAR, D-37].
   WhatsApp queda fuera [D-38]. El correo usa `smtplib` de la biblioteca estándar en un
   hilo aparte, sin dependencias nuevas.
3. **Reintentos con espera creciente.** Un fallo transitorio (sin red, servidor caído,
   código 4xx) deja el mensaje `failed` y lo reprograma con 30 s, 1, 2, 4... minutos,
   con tope de 30 min. Al llegar a `NOTIFICATION_MAX_ATTEMPTS` (20) o ante un fallo
   permanente (dirección rechazada, código 5xx) pasa a `dead` y aparece una alerta
   "no se pudo enviar" [D-39].
4. **Al menos una vez, sin duplicar en pantalla.** La alerta tiene una restricción única
   (mensaje, tipo) e `INSERT ... ON CONFLICT DO NOTHING`: si un reintento repite la
   entrega, no aparece dos veces. El correo puede repetirse solo si el servidor SMTP lo
   aceptó y la base cayó antes de marcarlo; se acepta.
5. **Recordatorios obsoletos.** Si la cita ya no está pendiente o confirmada, el mensaje
   pasa a `cancelled`. Si la cita ya empezó, a `dead` con motivo `expired`.
6. **Worker dentro de la API en la nube.** Con `WORKER_IN_API=true` la API corre el mismo
   ciclo en segundo plano [D-40]. En el perfil local sigue el contenedor `worker`.
7. **Privacidad.** La cola y la auditoría guardan ids, tipo y código de error, nunca el
   texto del correo ni la dirección. La consulta de la cola (`/notifications`) no devuelve
   el contenido.

## Consecuencias

- El criterio "un correo falla sin internet y sale solo al volver" se cumple sin
  intervención: el reintento llega cuando vence su espera.
- Un administrador ve la cola y puede reencolar un mensaje `failed` o `dead`.
- Un correo de prueba (`POST /notifications/test-email`) permite validar la configuración
  SMTP desde la aplicación.
- Si Render duerme la API por inactividad, los recordatorios salen cuando despierta.
