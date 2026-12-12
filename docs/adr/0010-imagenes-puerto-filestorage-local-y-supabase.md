# ADR-0010 — Imágenes: puerto FileStorage con disco local y Supabase Storage

- Estado: propuesta [POR CONFIRMAR] (2026-12-12)

## Contexto

Las radiografías y fotos de cada paciente salen del software de cada equipo; la doctora
pidió no fusionar ese software con SmileOS. La clínica guarda los archivos en su propio
servidor y la demostración en la nube no tiene disco persistente (Render). ADR-0002 ya
previó un puerto `FileStorage` elegido por `STORAGE_BACKEND`.

## Decisión

1. **Puerto `FileStorage`** (`app/shared/ports.py`) con tres operaciones: `save`, `read` y
   `delete`, por clave. El negocio no sabe dónde queda el archivo.
2. **Dos adaptadores** (`app/shared/storage.py`):
   - `LocalFileStorage`: disco bajo `STORAGE_LOCAL_PATH` (volumen `uploads` en Docker).
     Escritura atómica (archivo temporal y enlace), nunca reemplaza un archivo.
   - `SupabaseFileStorage`: API REST de Supabase Storage con la clave `service_role`, en un
     bucket **privado** que la API crea al arrancar. La clave nunca llega al navegador.
   - Los dos pasan la misma batería de pruebas (`tests/test_storage.py`) y las pruebas de
     la API de imágenes corren con ambos (`tests/test_imaging.py`).
3. **Descarga solo a través de la API**, con sesión iniciada y `Cache-Control: private,
   no-store`. No hay enlaces públicos ni firmados.
4. **El tipo se reconoce por el contenido** (JPEG, PNG, WebP, TIFF, DICOM), no por el
   nombre ni por lo que declara el navegador. Tamaño máximo `MAX_UPLOAD_MB` (20 MB; nginx
   acepta 25 MB).
5. **Primero el archivo, después la fila.** Si la fila falla, el archivo se borra. La clave
   es `patients/<paciente>/<imagen>.<ext>`: no lleva nombres ni datos personales.
6. **Borrado lógico** con motivo (solo `admin`): la imagen deja de verse, pero el archivo y
   la fila se conservan como historia clínica.
7. Si la nube está configurada a medias (`STORAGE_BACKEND=supabase` sin URL o sin clave),
   la API arranca igual y las operaciones con archivos responden 503 con un mensaje claro.

## Consecuencias

- Respaldo: en local hay que respaldar la base **y** el volumen `uploads` (S9).
- Se agregan las dependencias `httpx` (antes solo de desarrollo) y `python-multipart`.
- Las imágenes muy grandes (tomografías completas) pueden superar el límite: se sube la
  exportación que el equipo genera para consulta (D-27).
