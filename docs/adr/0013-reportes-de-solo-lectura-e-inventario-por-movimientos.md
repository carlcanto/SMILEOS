# ADR-0013 — Reportes de solo lectura, bitácora consultable e inventario por movimientos

- Estado: propuesta [POR CONFIRMAR] (2026-12-12)

## Contexto

S8 convierte los datos acumulados en números para decidir (inasistencias, ingresos,
pacientes nuevos), deja consultar la bitácora y lleva el control de insumos que hoy el
frontend guarda solo en el navegador. Los reportes no deben poner en riesgo lo clínico y
las existencias tienen que poder explicarse ("¿por qué hay 4 cajas?").

## Decisión

1. **Reportes en SQL, sin tablas nuevas.** Módulo `reports` que solo lee: consultas
   agregadas (`count(*) FILTER`, `sum`, `unnest` de motivos) agrupadas por día en la zona
   de la clínica con `timezone(zona, instante)`. Un periodo son días completos en la hora
   de Panamá, ambos incluidos, hasta 366 días. Los días sin datos aparecen con cero, para
   que el frontend dibuje la serie completa.
2. **Definiciones de los indicadores** [POR CONFIRMAR, D-45]: el total de citas no cuenta
   las `reprogramada` (la cita nueva ya cuenta); la tasa de inasistencia es
   `no_asistio / (atendida + no_asistio)`; los ingresos excluyen cobros anulados y se
   cuentan por la fecha en que se cobró.
3. **Bitácora consultable.** `GET /audit-log` con filtros y paginación por cursor
   (fecha, id), que no se degrada con el tamaño de la tabla como `OFFSET`. Índice nuevo
   `(entity_type, entity_id, occurred_at)` para el historial de una entidad. Consultar la
   bitácora también queda registrado.
4. **Inventario por movimientos.** `inventory_items` guarda los datos del producto;
   `inventory_movements` (inicial, entrada, salida, ajuste) guarda cada cambio con su
   signo. La existencia es la suma de los movimientos: no hay una columna que pueda
   desincronizarse. Los movimientos son de solo inserción (disparador); un error se corrige
   con un ajuste por conteo.
5. **Sin existencias negativas bajo concurrencia.** Registrar un movimiento bloquea la
   fila del producto (`SELECT ... FOR UPDATE`), suma y valida dentro de la misma
   transacción.
6. **Código único entre productos activos**, sin distinguir mayúsculas, con un índice
   único parcial; un producto retirado libera su código.

## Consecuencias

- Los reportes se pueden comparar contra datos de prueba conocidos (criterio de S8).
- Sumar movimientos es suficiente para el volumen de una clínica (cientos de productos);
  si creciera, se agregaría una vista materializada sin cambiar la API.
- El inventario no descuenta insumos automáticamente al atender una cita; queda para
  cuando la clínica defina el alcance (D-47).
