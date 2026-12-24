#!/usr/bin/env bash
# Respaldo del perfil local: la base de datos (pg_dump, formato custom) y las imágenes.
#
#   Uso:  deploy/respaldos/respaldar.sh            (desde cualquier carpeta)
#   Programar (cron, todos los días a las 22:00):
#         0 22 * * *  /ruta/a/SMILEOS/deploy/respaldos/respaldar.sh >> /var/log/smileos-respaldo.log 2>&1
#
# Variables (en deploy/.env o en el entorno):
#   BACKUP_DIR   carpeta destino (por defecto deploy/respaldos/archivos)
#   BACKUP_KEEP  cuántos respaldos conservar (por defecto 14)
# Una copia en el mismo disco no protege de un disco dañado: copie BACKUP_DIR a otro
# medio (disco externo o nube) [POR CONFIRMAR, D-51].
source "$(dirname "$0")/comun.sh"

SKIP_UPLOADS=false
while [ $# -gt 0 ]; do
  case "$1" in
    --local) MODE=local ;;
    --sin-imagenes) SKIP_UPLOADS=true ;;
    *) echo "Opción desconocida: $1" >&2; exit 2 ;;
  esac
  shift
done
configure

DEST="${BACKUP_DIR:-$(env_value BACKUP_DIR "$DEPLOY_DIR/respaldos/archivos")}"
KEEP="${BACKUP_KEEP:-$(env_value BACKUP_KEEP 14)}"
umask 077
mkdir -p "$DEST"
stamp="$(date +%Y%m%d-%H%M%S)"
dump="$DEST/smileos-$stamp.dump"

log "Respaldando la base $DB_NAME"
db pg_dump -U "$DB_USER" -d "$DB_NAME" --format=custom --no-owner --no-privileges > "$dump.parcial"
mv "$dump.parcial" "$dump"

if [ "$MODE" = compose ] && [ "$SKIP_UPLOADS" = false ]; then
  log "Respaldando las imágenes"
  "${COMPOSE[@]}" exec -T api tar -C /srv/uploads -czf - . > "$DEST/imagenes-$stamp.tar.gz.parcial"
  mv "$DEST/imagenes-$stamp.tar.gz.parcial" "$DEST/imagenes-$stamp.tar.gz"
fi

(cd "$DEST" && sha256sum -- *"-$stamp".* > "suma-$stamp.sha256")

# Conserva los KEEP respaldos más recientes (con sus imágenes y sumas).
mapfile -t old < <(ls -1 "$DEST"/smileos-*.dump 2>/dev/null | sort -r | tail -n +"$((KEEP + 1))")
for file in "${old[@]}"; do
  old_stamp="$(basename "$file" .dump)"
  old_stamp="${old_stamp#smileos-}"
  rm -f -- "$DEST/smileos-$old_stamp.dump" "$DEST/imagenes-$old_stamp.tar.gz" \
    "$DEST/suma-$old_stamp.sha256"
done

log "Listo: $dump"
echo "$dump"
