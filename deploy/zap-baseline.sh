#!/usr/bin/env bash
# Análisis pasivo de seguridad con OWASP ZAP (baseline) contra una instalación de SmileOS.
#
#   Uso:  deploy/zap-baseline.sh http://IP-DEL-SERVIDOR          (perfil local, por nginx)
#         deploy/zap-baseline.sh https://smileos-api.onrender.com (API en la nube)
#
# Requiere Docker. Recorre la web y la API sin iniciar sesión ni enviar formularios (no
# cambia datos) y deja el informe en deploy/zap-informe/. Se corre contra una instalación de
# prueba, no contra la de la clínica en horario de atención.
set -euo pipefail

target="${1:?Indique la URL, por ejemplo http://192.168.1.10}"
out="$(cd "$(dirname "$0")" && pwd)/zap-informe"
mkdir -p "$out"
chmod 777 "$out" # el contenedor de ZAP escribe con otro usuario

docker run --rm --network host -v "$out:/zap/wrk:rw" ghcr.io/zaproxy/zaproxy:stable \
  zap-baseline.py -t "$target" -r informe.html -J informe.json -I

echo "Informe: $out/informe.html"
