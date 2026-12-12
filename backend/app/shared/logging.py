"""Logs en JSON con el identificador de la petición.

Nunca se registran cuerpos de petición, parámetros de consulta ni datos clínicos.
"""

import json
import logging
import re
from contextvars import ContextVar
from datetime import UTC, datetime

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

_STANDARD_ATTRS = set(logging.makeLogRecord({}).__dict__) | {"message", "asctime"}

# Postgres copia valores de la fila en sus mensajes de error (por ejemplo "Key (email)=(...)
# already exists" o "Failing row contains (...)"). Una traza de un error inesperado no debe
# llevar datos personales ni clínicos a los logs: se dejan los nombres de las columnas y se
# quitan los valores. Los parámetros de las consultas ya los oculta el engine
# (hide_parameters, en shared/db.py).
_REDACTIONS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"Key \(([^)]*)\)=\(.*?\)(?= already exists| is not present| conflicts|$)", re.M
        ),
        r"Key (\1)=(…)",
    ),
    (re.compile(r"Failing row contains .*"), "Failing row contains (…)"),
    (re.compile(r'(invalid input (?:syntax|value) for [^:]*): ".*?"'), r'\1: "…"'),
    # asyncpg, al convertir un parámetro: "invalid input for query argument $1: '...' (...)".
    (re.compile(r"(invalid input for query argument \$\d+): .*"), r"\1: (…)"),
    (re.compile(r'(value too long for type [^\n]*?)(?:: ".*?")?$', re.M), r"\1"),
)


_QUOTED = re.compile(r"'[^'\n]*'|\"[^\"\n]*\"")
_TRACEBACK_HEADERS = ("Traceback", "During handling", "The above exception")


def redact(text: str) -> str:
    for pattern, replacement in _REDACTIONS:
        text = pattern.sub(replacement, text)
    # Además, en los mensajes de las excepciones (las líneas sin sangría; las del código
    # fuente de la traza van con sangría) se vacía todo texto entre comillas: ahí suelen ir
    # los valores, como en "invalid UUID '...'".
    lines = []
    for line in text.splitlines():
        if line and not line[0].isspace() and not line.startswith(_TRACEBACK_HEADERS):
            line = _QUOTED.sub(lambda m: m.group(0)[0] + "…" + m.group(0)[0], line)
        lines.append(line)
    return "\n".join(lines)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        request_id = request_id_var.get()
        if request_id:
            payload["request_id"] = request_id
        for key, value in record.__dict__.items():
            if key not in _STANDARD_ATTRS:
                payload[key] = value
        if record.exc_info:
            payload["exc_info"] = redact(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())
    # Uvicorn ya imprime su propio acceso; el middleware de la app registra el suyo.
    logging.getLogger("uvicorn.access").disabled = True
    # Uvicorn trae sus propios handlers de texto plano: con ellos, la traza de un error 500
    # ("Exception in ASGI application") salía sin pasar por redact(). Se envían al handler
    # JSON de la raíz.
    for name in ("uvicorn", "uvicorn.error"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers = []
        uvicorn_logger.propagate = True
