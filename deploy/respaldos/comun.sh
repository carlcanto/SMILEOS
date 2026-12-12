# Funciones compartidas por respaldar.sh, verificar-restauracion.sh y restaurar.sh.
# No se ejecuta solo: se carga con "source".
#
# Dos modos:
#   - Por defecto, Docker Compose del perfil local: los comandos de Postgres corren dentro
#     del contenedor "db" y las imágenes se leen del contenedor "api" (/srv/uploads).
#   - Con --local, los binarios de Postgres de esta computadora y las variables estándar
#     PGHOST, PGPORT, PGUSER, PGPASSWORD y PGDATABASE (lo usan las pruebas automáticas).

set -euo pipefail

DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPOSE=(docker compose -f "$DEPLOY_DIR/docker-compose.local.yml")
MODE=compose

# Lee una variable de deploy/.env sin ejecutar el archivo (tiene valores con espacios).
env_value() {
  local name="$1" default="$2" line=""
  if [ -f "$DEPLOY_DIR/.env" ]; then
    line="$(grep -E "^${name}=" "$DEPLOY_DIR/.env" | tail -n 1 || true)"
  fi
  if [ -n "$line" ]; then printf '%s' "${line#*=}"; else printf '%s' "$default"; fi
}

configure() {
  if [ "$MODE" = local ]; then
    DB_USER="${PGUSER:?Defina PGUSER}"
    DB_NAME="${PGDATABASE:?Defina PGDATABASE}"
  else
    DB_USER="$(env_value POSTGRES_USER smileos)"
    DB_NAME="$(env_value POSTGRES_DB smileos)"
  fi
}

# Ejecuta un comando de Postgres (pg_dump, psql, ...) con la entrada estándar conectada.
db() {
  if [ "$MODE" = local ]; then
    "$@"
  else
    "${COMPOSE[@]}" exec -T db "$@"
  fi
}

# Conteo exacto de filas de cada tabla de la base indicada: "tabla|filas", ordenado.
row_counts() {
  local database="$1"
  db psql -X -q -At -v ON_ERROR_STOP=1 -U "$DB_USER" -d "$database" <<'SQL'
SELECT format('SELECT %L || ''|'' || count(*) FROM public.%I', tablename, tablename)
FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename
\gexec
SQL
}

log() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >&2; }
