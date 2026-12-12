"""Servidor falso de Supabase Storage para las pruebas (sin red).

Imita las respuestas de la API REST que usa ``SupabaseFileStorage``: 200 al subir, 400 con
``Duplicate`` si la clave existe, y 400 o 404 con ``not_found`` si el objeto no está.
"""

import json

import httpx

SERVICE_KEY = "clave-de-servicio-falsa"
BASE_URL = "https://proyecto.supabase.co"


class FakeSupabaseStorage:
    def __init__(self, *, not_found_status: int = 400) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}
        self.buckets: set[str] = set()
        self.down = False
        self.not_found_status = not_found_status

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handle))

    @staticmethod
    def _error(status: int, code: str, error: str) -> httpx.Response:
        body = {"statusCode": code, "error": error, "message": error}
        return httpx.Response(status, content=json.dumps(body).encode())

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("sin conexión", request=request)
        if request.headers.get("authorization") != f"Bearer {SERVICE_KEY}":
            return self._error(400, "403", "Unauthorized")
        path = request.url.path.removeprefix("/storage/v1/")
        if path == "bucket" and request.method == "POST":
            bucket = json.loads(request.content)["id"]
            if bucket in self.buckets:
                return self._error(400, "409", "Duplicate")
            self.buckets.add(bucket)
            return httpx.Response(200, json={"name": bucket})
        assert path.startswith("object/"), path
        key = path.removeprefix("object/")
        if request.method == "POST":
            if key in self.objects:
                return self._error(400, "409", "Duplicate")
            self.objects[key] = (request.content, request.headers["content-type"])
            return httpx.Response(200, json={"Key": key})
        if key not in self.objects:
            return self._error(self.not_found_status, "404", "not_found")
        if request.method == "GET":
            content, content_type = self.objects[key]
            return httpx.Response(200, content=content, headers={"content-type": content_type})
        if request.method == "DELETE":
            del self.objects[key]
            return httpx.Response(200, json={"message": "Successfully deleted"})
        return self._error(400, "405", "Method not allowed")  # pragma: no cover
