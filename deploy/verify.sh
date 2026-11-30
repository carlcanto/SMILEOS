#!/usr/bin/env bash
# Verificación de un despliegue de SmileOS, local o en la nube.
#
# Uso:
#   VERIFY_EMAIL=admin@clinica.local VERIFY_PASSWORD='...' deploy/verify.sh http://localhost
#   VERIFY_EMAIL=... VERIFY_PASSWORD=... deploy/verify.sh https://smileos-api.onrender.com
#   deploy/verify.sh http://localhost --full     # agrega la prueba de reuso del token de refresco
#
# El argumento es la dirección base: en local, la de nginx (la web); en la nube, la de la API.
# Sin VERIFY_EMAIL y VERIFY_PASSWORD solo se comprueban las rutas públicas.
# Requisitos: bash y curl. La contraseña se recibe por variable de entorno, no por argumento.

set -u

BASE="${1:-}"
FULL=0
[ "${2:-}" = "--full" ] && FULL=1
if [ -z "$BASE" ]; then
  sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'
  exit 2
fi
BASE="${BASE%/}"

PASS=0
FAIL=0
ok() { PASS=$((PASS + 1)); printf '  OK     %s\n' "$1"; }
bad() { FAIL=$((FAIL + 1)); printf '  FALLA  %s\n' "$1"; }
check() { # check "descripción" "esperado" "obtenido"
  if [ "$2" = "$3" ]; then ok "$1"; else bad "$1 (esperado $2, obtenido $3)"; fi
}
status() { curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$@"; }
body() { curl -s --max-time 20 "$@"; }
field() { # field nombre  <  json  → primer valor de cadena con esa clave
  sed -n "s/.*\"$1\" *: *\"\([^\"]*\)\".*/\1/p" | head -n 1
}

echo "Verificando $BASE"

echo "Salud"
# Directo a la API la salud está en /health; detrás de nginx, en /api/health.
# (nginx devuelve la web ante cualquier ruta desconocida, así que se mira el contenido, no el estado.)
case "$(body "$BASE/health")" in
  *'"status"'*) HEALTH="$BASE/health" ;;
  *) HEALTH="$BASE/api/health" ;;
esac
case "$(body "$HEALTH")" in
  *'"status":"ok"'*) ok "el proceso responde ($HEALTH)" ;;
  *) bad "el proceso no responde en $HEALTH" ;;
esac
READY="$(body "$HEALTH/ready")"
case "$READY" in
  *'"database":"up"'*) ok "la base de datos responde (/ready)" ;;
  *) bad "la base de datos no responde: $READY" ;;
esac
PROFILE="$(printf '%s' "$READY" | field profile)"
[ -n "$PROFILE" ] && echo "         perfil informado: $PROFILE"

echo "Rutas públicas"
if [ "$(status "$BASE/api/v1/config/public")" = "200" ]; then API="$BASE/api"; else API="$BASE"; fi
check "configuración pública" "200" "$(status "$API/v1/config/public")"
check "ruta protegida sin sesión responde 401" "401" "$(status "$API/v1/auth/me")"
UNAUTH="$(body "$API/v1/auth/me")"
case "$UNAUTH" in
  *'"error"'*'"code"'*'"request_id"'*) ok "el error usa el formato único" ;;
  *) bad "el error no usa el formato único: $UNAUTH" ;;
esac

if [ "$(status "$BASE/config.json")" = "200" ]; then
  echo "Frontend"
  check "la web responde" "200" "$(status "$BASE/")"
  check "config.json disponible" "200" "$(status "$BASE/config.json")"
fi

if [ -z "${VERIFY_EMAIL:-}" ] || [ -z "${VERIFY_PASSWORD:-}" ]; then
  echo "Sesión: omitida (defina VERIFY_EMAIL y VERIFY_PASSWORD para probarla)"
else
  echo "Sesión"
  BAD_LOGIN="$(body -X POST "$API/v1/auth/login" -H 'content-type: application/json' \
    -d "{\"email\":\"$VERIFY_EMAIL\",\"password\":\"contrasena-incorrecta-xyz\"}")"
  case "$BAD_LOGIN" in
    *invalid_credentials*) ok "una contraseña incorrecta se rechaza (invalid_credentials)" ;;
    *) bad "la contraseña incorrecta no se rechazó como se esperaba: $BAD_LOGIN" ;;
  esac

  LOGIN="$(body -X POST "$API/v1/auth/login" -H 'content-type: application/json' \
    -d "{\"email\":\"$VERIFY_EMAIL\",\"password\":\"$VERIFY_PASSWORD\"}")"
  ACCESS="$(printf '%s' "$LOGIN" | field access_token)"
  REFRESH="$(printf '%s' "$LOGIN" | field refresh_token)"
  if [ -n "$ACCESS" ] && [ -n "$REFRESH" ]; then
    ok "el inicio de sesión entrega los dos tokens"
    ME="$(body "$API/v1/auth/me" -H "Authorization: Bearer $ACCESS")"
    case "$ME" in
      *"$VERIFY_EMAIL"*) ok "/auth/me devuelve al usuario de la sesión" ;;
      *) bad "/auth/me no devuelve al usuario: $ME" ;;
    esac

    NEXT="$(body -X POST "$API/v1/auth/refresh" -H 'content-type: application/json' -d "{\"refresh_token\":\"$REFRESH\"}")"
    NEW_REFRESH="$(printf '%s' "$NEXT" | field refresh_token)"
    NEW_ACCESS="$(printf '%s' "$NEXT" | field access_token)"
    if [ -n "$NEW_REFRESH" ] && [ "$NEW_REFRESH" != "$REFRESH" ]; then ok "la renovación entrega un token de refresco nuevo"; else bad "la renovación falló: $NEXT"; fi

    if [ "$FULL" = "1" ]; then
      REUSE="$(status -X POST "$API/v1/auth/refresh" -H 'content-type: application/json' -d "{\"refresh_token\":\"$REFRESH\"}")"
      check "reusar un refresco ya gastado se rechaza (cierra las sesiones del usuario)" "401" "$REUSE"
    else
      echo "         (use --full para probar el reuso del token de refresco)"
      check "cerrar sesión (logout)" "204" "$(status -X POST "$API/v1/auth/logout" -H "Authorization: Bearer ${NEW_ACCESS:-$ACCESS}" -H 'content-type: application/json' -d "{\"refresh_token\":\"${NEW_REFRESH:-$REFRESH}\"}")"
    fi
  else
    bad "no se pudo iniciar sesión con VERIFY_EMAIL: $LOGIN"
  fi
fi

echo
echo "Resultado: $PASS correctas, $FAIL con falla"
[ "$FAIL" -eq 0 ]
