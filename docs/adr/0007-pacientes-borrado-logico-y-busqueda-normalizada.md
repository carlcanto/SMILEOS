# ADR-0007 — Pacientes: borrado lógico, cédula única entre fichas vigentes y búsqueda normalizada

- Estado: propuesta (2026-12-12) **[POR CONFIRMAR]** con el autor del frontend

## Contexto

El paciente es la entidad central: citas, expediente, imágenes y pagos dependen de él. Una
ficha clínica no se puede perder (es un registro de salud), pero la recepción necesita
corregir errores, como una ficha duplicada. El frontend busca por cédula, nombres o teléfono
sin distinguir tildes ni mayúsculas.

## Opciones consideradas

| Tema | Opción elegida | Alternativa descartada |
| --- | --- | --- |
| Eliminar una ficha | Borrado lógico (`deleted_at`, `deleted_by`), solo el administrador, con restauración | `DELETE` real: rompe las llaves foráneas del expediente y borra un registro clínico |
| Cédula duplicada | Índice único **parcial** `WHERE deleted_at IS NULL` | Índice único total: una ficha borrada bloquearía a la persona para siempre |
| Número de expediente | Columna `IDENTITY` de Postgres | `COUNT()+1`: repite números con dos altas simultáneas |
| Búsqueda | Columna `search_text` (minúsculas y sin tildes, calculada por el dominio) con índice de trigramas `pg_trgm` | Extensión `unaccent` en cada consulta: su función no es inmutable y no se puede indexar directamente |
| Antecedentes | Una tabla 1:1 con columnas explícitas; `NULL` = no se preguntó | Un único `jsonb`: no valida tipos en la base y complica los reportes |
| Consentimientos | Tabla de solo inserción; el vigente es el más reciente de cada tipo | Tres casillas en la ficha: se pierde cuándo y quién registró la aceptación o la revocación |

## Decisión

Se aplican las opciones elegidas de la tabla. El alta guarda ficha, antecedentes y
consentimientos en una sola transacción, porque el formulario del frontend es un asistente que
se envía de una vez. La auditoría guarda qué campos cambiaron, nunca sus valores.

## Consecuencias

- Una ficha borrada desaparece de la búsqueda y del detalle para recepción y odontología; el
  administrador la sigue viendo con `include_deleted=true` y puede restaurarla. Si mientras
  tanto se registró otra ficha con la misma cédula, la restauración devuelve 409.
- `pg_trgm` debe estar disponible: viene con Postgres y Supabase lo permite.
- El rol `soporte` no accede a datos de pacientes.
