"""Límite de tamaño del cuerpo de las peticiones.

En la red local nginx corta en 25 MB (``client_max_body_size``), pero en la nube la API se
publica sin nginx: sin este límite, una sola petición grande, incluso sin sesión, se carga
entera en memoria antes de validarse. Las subidas de imágenes (``multipart/form-data``)
aceptan ``MAX_UPLOAD_MB`` más un margen para los demás campos del formulario; el resto de
la API trabaja con JSON pequeño.
"""

from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.shared.errors import PAYLOAD_TOO_LARGE_MESSAGE, error_response

JSON_BODY_LIMIT = 1024 * 1024  # [POR CONFIRMAR, D-67]
FORM_OVERHEAD = 1024 * 1024


class PayloadTooLarge(HTTPException):
    def __init__(self) -> None:
        super().__init__(status_code=413, detail=PAYLOAD_TOO_LARGE_MESSAGE)


class BodySizeLimitMiddleware:
    def __init__(self, app: ASGIApp, max_upload_bytes: int) -> None:
        self.app = app
        self.upload_limit = max_upload_bytes + FORM_OVERHEAD

    def _limit(self, scope: Scope) -> int:
        for name, value in scope["headers"]:
            if name == b"content-type" and value.lower().startswith(b"multipart/form-data"):
                return self.upload_limit
        return JSON_BODY_LIMIT

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = self._limit(scope)
        declared = next((v for k, v in scope["headers"] if k == b"content-length"), None)
        if declared is not None and declared.isdigit() and int(declared) > limit:
            # Se rechaza sin leer el cuerpo.
            response = error_response(
                Request(scope), 413, "payload_too_large", PAYLOAD_TOO_LARGE_MESSAGE
            )
            await response(scope, receive, send)
            return

        received = 0

        async def limited_receive() -> Message:
            # Sin Content-Length (envío por partes) se cuenta lo que va llegando.
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise PayloadTooLarge
            return message

        await self.app(scope, limited_receive, send)
