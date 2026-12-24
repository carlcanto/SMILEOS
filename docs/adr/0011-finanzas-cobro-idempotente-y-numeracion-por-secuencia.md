# ADR-0011 — Finanzas: cobro idempotente, numeración por secuencia y cierre con bloqueo

- Estado: propuesta [POR CONFIRMAR] (2026-12-12)

## Contexto

Con dinero no puede haber cobros dobles por un doble clic o un reintento de red, ni dos
comprobantes con el mismo número aunque dos personas cobren a la vez. El cierre de caja
tiene que contar cada cobro una sola vez. El cobro en línea está fuera del alcance: el
sistema registra lo que la clínica ya cobró (efectivo, tarjeta, Yappy, transferencia).

## Decisión

1. **Idempotencia por cabecera.** `POST /payments` exige `Idempotency-Key` (el frontend
   genera un UUID al abrir el formulario). La clave es única en la tabla. Si llega de nuevo
   con los mismos datos se devuelve el cobro ya creado (200, `Idempotent-Replayed: true`);
   con datos distintos, 422 `idempotency_key_reused`. Dos peticiones simultáneas con la
   misma clave se resuelven con `INSERT ... ON CONFLICT DO NOTHING`: una crea, la otra
   recibe el mismo cobro.
2. **Número de comprobante por la base.** Columna `GENERATED ALWAYS AS IDENTITY` (una
   secuencia) y única. Nunca `COUNT() + 1`. Los números son únicos y crecientes, pero
   **puede haber saltos** (una transacción que falla consume su número) [POR CONFIRMAR,
   D-35].
3. **Cobros inmutables.** No se borran ni se editan: se anulan con motivo (solo `admin`) y
   el número queda usado. Un disparador de la base lo garantiza aunque alguien entre por
   SQL.
4. **Cierre de caja con bloqueo.** El cierre toma con un único `UPDATE ... RETURNING`
   todos los cobros abiertos hasta ese instante. Las filas quedan bloqueadas: un cierre
   simultáneo espera y ya no las ve. Un cierre sin cobros se rechaza (409). Un cobro que ya
   entró a un cierre no se puede anular.

   *Actualización:* el bloqueo de filas no bastaba. Dos cierres simultáneos pueden tomar
   las mismas filas en distinto orden (una anulación cambia el lugar físico de la fila) y
   Postgres aborta uno por bloqueo mutuo, que llegaba al usuario como error 500. Ahora cada
   cierre toma antes un candado de Postgres para toda la transacción
   (`pg_advisory_xact_lock`), así los cierres van de a uno: el que espera corre su
   `UPDATE` cuando el otro terminó y responde 409 `nothing_to_close`. El candado se suelta
   solo al confirmar o deshacer, y sirve igual con varias instancias de la API y con el
   *Session pooler* de Supabase. Las anulaciones no lo toman: bloquean un solo cobro y no
   forman ciclo con un único cierre.
5. **Comprobante PDF al vuelo** con fpdf2 (sin servicios externos), a partir de los datos
   guardados. No se almacena el PDF: el cobro es la fuente de verdad.

## Consecuencias

- El comprobante es un recibo interno, **no una factura fiscal** (D-30).
- Se agrega la dependencia `fpdf2` (con Pillow y fontTools).
- La auditoría registra cobros, anulaciones y cierres sin montos ni conceptos (NORMAS).
