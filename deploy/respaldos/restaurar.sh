#!/usr/bin/env bash
# Restaura un respaldo SOBRE la base de la clínica (reemplaza todos los datos actuales).
# Antes, pruebe el respaldo con verificar-restauracion.sh.
#
#   Uso:  deploy/respaldos/restaurar.sh --si deploy/respaldos/archivos/smileos-AAAAMMDD-HHMMSS.dump
#
# Detiene la API y el worker mientras restaura y los vuelve a levantar al final. Si existe
# imagenes-AAAAMMDD-HHMMSS.tar.gz junto al respaldo, también restaura las imágenes.
source "$(dirname "$0")/comun.sh"

dump=""
confirmed=false
while [ $# -gt 0 ]; do
  case "$1" in
    --local) MODE=local ;;
    --si) confirmed=true ;;
    -*) echo "Opción desconocida: $1" >&2; exit 2 ;;
    *) dump="$1" ;;
  esac
  shift
done
[ -n "$dump" ] && [ -f "$dump" ] || { echo "Indique un archivo .dump existente" >&2; exit 2; }
if [ "$confirmed" != true ]; then
  echo "Esto reemplaza los datos actuales de la base. Repita el comando con --si para confirmar." >&2
  exit 2
fi
configure

stamp="$(basename "$dump" .dump)"
stamp="${stamp#smileos-}"
sums="$(dirname "$dump")/suma-$stamp.sha256"
[ -f "$sums" ] && (cd "$(dirname "$dump")" && sha256sum --quiet -c "suma-$stamp.sha256")

if [ "$MODE" = compose ]; then
  log "Deteniendo api y worker"
  "${COMPOSE[@]}" stop api worker
  trap '"${COMPOSE[@]}" start api worker >/dev/null' EXIT
fi

log "Restaurando $dump en $DB_NAME"
db pg_restore -U "$DB_USER" -d "$DB_NAME" --clean --if-exists --no-owner --no-privileges \
  --exit-on-error < "$dump"

images="$(dirname "$dump")/imagenes-$stamp.tar.gz"
if [ "$MODE" = compose ] && [ -f "$images" ]; then
  log "Restaurando las imágenes"
  "${COMPOSE[@]}" run --rm -T --no-deps --entrypoint sh api \
    -c 'find /srv/uploads -mindepth 1 -delete && tar -C /srv/uploads -xzf -' < "$images"
fi
log "Restauración terminada"
