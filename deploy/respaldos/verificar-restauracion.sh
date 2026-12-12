#!/usr/bin/env bash
# Prueba que un respaldo se puede restaurar, sin tocar la base de la clínica: lo restaura
# en una base aparte, revisa que esté completo y la borra.
#
#   Uso:  deploy/respaldos/verificar-restauracion.sh deploy/respaldos/archivos/smileos-AAAAMMDD-HHMMSS.dump
#
# Imprime "tabla|filas" de la base restaurada. Termina con error si la suma de control no
# coincide, si pg_restore falla, si falta la versión de las migraciones o si falta alguna
# tabla del respaldo.
source "$(dirname "$0")/comun.sh"

dump=""
while [ $# -gt 0 ]; do
  case "$1" in
    --local) MODE=local ;;
    -*) echo "Opción desconocida: $1" >&2; exit 2 ;;
    *) dump="$1" ;;
  esac
  shift
done
[ -n "$dump" ] && [ -f "$dump" ] || { echo "Indique un archivo .dump existente" >&2; exit 2; }
configure

stamp="$(basename "$dump" .dump)"
stamp="${stamp#smileos-}"
sums="$(dirname "$dump")/suma-$stamp.sha256"
if [ -f "$sums" ]; then
  (cd "$(dirname "$dump")" && sha256sum --quiet -c "suma-$stamp.sha256")
  log "Suma de control correcta"
else
  log "Aviso: no hay archivo de suma de control"
fi

check_db="${RESTORE_CHECK_DB:-smileos_verificacion}"
cleanup() { db dropdb -U "$DB_USER" --maintenance-db="$DB_NAME" --if-exists "$check_db" || true; }
trap cleanup EXIT
cleanup
db createdb -U "$DB_USER" --maintenance-db="$DB_NAME" "$check_db"

log "Restaurando en la base temporal $check_db"
db pg_restore -U "$DB_USER" -d "$check_db" --no-owner --no-privileges --exit-on-error < "$dump"

version="$(db psql -X -At -U "$DB_USER" -d "$check_db" -c 'SELECT version_num FROM alembic_version')"
[ -n "$version" ] || { echo "La base restaurada no tiene versión de migraciones" >&2; exit 1; }
log "Versión de migraciones: $version"

expected="$(db pg_restore --list < "$dump" | grep -c ' TABLE DATA public ' || true)"
counts="$(row_counts "$check_db")"
actual="$(printf '%s\n' "$counts" | grep -c '|' || true)"
if [ "$actual" -lt "$expected" ]; then
  echo "Faltan tablas: el respaldo tiene $expected y la base restaurada $actual" >&2
  exit 1
fi
printf '%s\n' "$counts"
log "Restauración verificada: $actual tablas"
