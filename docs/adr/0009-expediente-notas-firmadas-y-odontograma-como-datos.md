# ADR-0009 — Expediente: notas firmadas inmutables y odontograma como datos versionados

- Estado: propuesta [POR CONFIRMAR] (2026-12-12)

## Contexto

El expediente clínico es un registro legal: lo que el odontólogo firma no debe cambiar
después, y cualquier corrección tiene que verse como corrección. El frontend dibuja el
odontograma y hoy lo guarda como HTML, lo que no se puede validar, consultar ni comparar
entre visitas. Además, al firmar la nota de una visita la cita debe quedar atendida, y no
puede quedar una cosa hecha sin la otra.

## Decisión

1. **Evoluciones firmadas de solo inserción.** `evolutions` y `evolution_addenda` tienen un
   disparador que rechaza UPDATE y DELETE (igual que `audit_log`). Para firmar, la API exige
   `confirmed: true` y el nombre de quien firma. Una corrección o un agregado es una adenda
   con autor y fecha. Una cita tiene como máximo una evolución (restricción única).
2. **Firmar atiende la cita en la misma transacción.** Si la evolución trae `appointment_id`,
   el expediente llama a la agenda (`MarkAttended`, sin confirmar la transacción): la cita
   pasa a `atendida`, su recordatorio se cancela y todo se confirma junto con la evolución.
   Si algo falla, no queda ni la nota ni el cambio de la cita.
3. **Odontograma y periodontograma como `jsonb` validado y versionado.** Cada guardado es
   una versión nueva en `dental_charts`; las anteriores quedan para comparar. El esquema
   Pydantic (`clinical/api/charts.py`) valida dientes en notación FDI según la dentición,
   hallazgos por diente y condiciones por superficie (O, M, D, V, L) de listas cerradas, y
   rechaza cualquier campo desconocido. El periodontograma guarda seis sitios por diente
   (profundidad, margen, sangrado, supuración, placa), movilidad y furca, y la API devuelve
   un resumen calculado.
4. **Planes por fases.** Un plan tiene ítems ordenados con estado (`propuesto`, `aprobado`,
   `en_proceso`, `completado`), dientes, costo estimado y fechas; el plan calcula total y
   avance. Solo se borra una fase `propuesta` que ninguna evolución cita.
5. **Documentos clínicos** (receta, referencia, incapacidad, consentimiento, constancia) no
   se editan: se anulan con motivo y se emite otro.
6. **Auditoría sin contenido clínico.** Se registran la acción, el registro y el paciente;
   nunca hallazgos, procedimientos, dosis ni el contenido del odontograma.

## Consecuencias

- El frontend tiene que pasar de guardar HTML a enviar el JSON del odontograma (D-19).
- Los catálogos de hallazgos y superficies quedan en código; ampliarlos es un cambio de
  código y de documentación, no de base.
- TRUNCATE no se bloquea (administración de la base, no de la app).
