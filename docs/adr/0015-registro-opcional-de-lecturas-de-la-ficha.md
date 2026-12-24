# ADR-0015 — Registro opcional de lecturas de la ficha clínica

- Estado: propuesta [POR CONFIRMAR, D-06] (2026-12-12)

## Contexto

La bitácora registra todas las escrituras desde S1. Saber también quién **vio** la ficha
de un paciente es habitual en sistemas de salud, pero multiplica las filas de la bitácora
(cada apertura de ficha) y es una decisión de la clínica. ADR-0007 la dejó para S8.

## Decisión

- Una variable, `AUDIT_READS` (por defecto `false`), activa el registro.
- Los endpoints que muestran datos clínicos de un paciente reciben la dependencia
  `ReadAuditDep` (`audit/api/reads.py`) y la llaman **después** de leer: una lectura que
  falla (404, 403) no queda como vista.
- Cada lectura es una fila `record_viewed` con `entity_type="patient"` y el id del
  paciente aunque se pida un registro hijo (una evolución, una imagen); `details` lleva solo
  `resource` (la parte vista) y, si aplica, `record_id`. Así "¿quién vio a este paciente?"
  es un solo filtro de `GET /audit-log`.
- No se registran la búsqueda ni el listado de pacientes (solo muestran nombres), ni los
  reportes ni la cuenta del paciente.

## Consecuencias

- Apagado, nada cambia. Encendido, cada lectura hace un `INSERT` y un `commit` más; con el
  volumen de la clínica es despreciable.
- Un endpoint clínico nuevo debe llamar a `ReadAuditDep`; `test_read_audit.py` cubre los
  principales.
