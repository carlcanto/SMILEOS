"""Cabeceras de seguridad que la API agrega a cada respuesta.

nginx agrega las suyas a la web (deploy/nginx/default.conf); estas cubren la API también
cuando se publica sin nginx, como en Render.
"""

from starlette.requests import Request
from starlette.responses import Response

# La documentación interactiva carga scripts y estilos de un CDN: no lleva CSP estricta.
DOCS_PATHS = frozenset({"/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"})

ALWAYS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
}
# Una respuesta JSON nunca debe ejecutar nada ni mostrarse dentro de otra página.
JSON_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
HSTS = "max-age=31536000"


def apply_security_headers(request: Request, response: Response) -> None:
    headers = response.headers
    for name, value in ALWAYS.items():
        headers.setdefault(name, value)
    path = request.url.path
    content_type = headers.get("content-type", "")
    if path not in DOCS_PATHS and content_type.startswith("application/json"):
        headers.setdefault("Content-Security-Policy", JSON_CSP)
    if path.startswith("/api/"):
        # Datos de pacientes: ni el navegador ni un proxy intermedio deben guardarlos.
        headers.setdefault("Cache-Control", "no-store")
    # Solo sobre HTTPS (Render, o nginx con TLS): en la red local por HTTP no aplica.
    if request.url.scheme == "https":
        headers.setdefault("Strict-Transport-Security", HSTS)
