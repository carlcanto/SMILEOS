"""Recorrido rápido de la API: los pasos principales de la guía de pruebas, de punta a punta.

Sirve para comprobar en un minuto que una instalación local responde como se espera antes
de probar a mano. Crea sus propios datos de prueba (una odontóloga, una recepcionista, un
consultorio, un paciente, una cita, un odontograma, una evolución, una imagen, un producto de
inventario y un cobro que luego anula), con nombres únicos en cada corrida, así que conviene
usarlo en una base de prueba, nunca en la de la clínica. No cierra la caja ni toca datos que
ya existan.

    ADMIN_PASSWORD='...' uv run python scripts/recorrido.py --email admin@ejemplo.com

Por defecto habla directo con la API del stack local (http://127.0.0.1:8001, la variable
API_PORT del compose). No conviene pasar por nginx (puerto 80): su límite de 10 inicios de
sesión por minuto cortaría el recorrido, que inicia sesión unas once veces. Solo acepta
direcciones locales (localhost, 127.0.0.1). Termina con código 1 si algún paso falla.
"""

import argparse
import os
import secrets
import sys
from datetime import date, datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

import httpx

PANAMA = timezone(timedelta(hours=-5))
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
ODONTOGRAM = {
    "dentition": "permanente",
    "teeth": [
        {"tooth": 16, "findings": ["endodoncia", "corona"], "surfaces": {}},
        {"tooth": 26, "findings": [], "surfaces": {"O": "caries", "M": "obturacion_resina"}},
    ],
}
# Encabezado de un PNG: basta para que la API reconozca el tipo de archivo.
PNG = b"\x89PNG\r\n\x1a\n" + bytes(64)


class Recorrido:
    def __init__(self, client: httpx.Client, api: str) -> None:
        self.client = client
        self.api = api
        self.results: list[tuple[str, bool]] = []

    def check(self, name: str, passed: bool, detail: object = "") -> bool:
        self.results.append((name, passed))
        print(("  bien   " if passed else "  FALLA  ") + name)
        if not passed:
            print(f"         {str(detail)[:300]}")
        return passed

    def call(self, method: str, path: str, token: str | None = None, **kwargs: Any) -> Any:
        headers = dict(kwargs.pop("headers", {}))
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return self.client.request(method, f"{self.api}{path}", headers=headers, **kwargs)

    def login(self, email: str, password: str) -> Any:
        return self.call("POST", "/auth/login", json={"email": email, "password": password})


def run(r: Recorrido, admin_email: str, admin_password: str) -> None:
    tag = secrets.token_hex(3)
    password = f"Recorrido-{secrets.token_hex(6)}"

    print("Sesión y usuarios")
    response = r.login(admin_email, admin_password)
    if not r.check("El administrador inicia sesión", response.status_code == 200, response.text):
        return
    admin = response.json()["access_token"]
    users = {}
    for key, roles, gender in (
        ("doctora", ["odontologo"], "femenino"),
        ("recepcion", ["recepcion"], None),
    ):
        body = {
            "email": f"{key}.{tag}@recorrido.local",
            "full_name": f"{key.capitalize()} Recorrido {tag}",
            "password": password,
            "roles": roles,
            "gender": gender,
        }
        created = r.call("POST", "/users", admin, json=body)
        r.check(f"Crear usuario {key}", created.status_code == 201, created.text)
        users[key] = created.json().get("id")
    dentist_login = r.login(f"doctora.{tag}@recorrido.local", password)
    reception_login = r.login(f"recepcion.{tag}@recorrido.local", password)
    if not r.check(
        "Los usuarios nuevos inician sesión",
        dentist_login.status_code == 200 and reception_login.status_code == 200,
        (dentist_login.status_code, reception_login.status_code),
    ):
        return
    dentist = dentist_login.json()["access_token"]
    reception = reception_login.json()["access_token"]
    reception_refresh = reception_login.json()["refresh_token"]

    print("S2 Pacientes")
    cedula = f"8-{secrets.randbelow(900) + 100}-{secrets.randbelow(9000) + 1000}"
    patient = r.call(
        "POST",
        "/patients",
        reception,
        json={
            "cedula": cedula,
            "first_name": "José",
            "last_name": f"Recorrido {tag}",
            "birth_date": "1985-03-10",
        },
    )
    if not r.check("Registrar paciente", patient.status_code == 201, patient.text):
        return
    patient_id = patient.json()["patient"]["id"]
    found = r.call("GET", "/patients", reception, params={"q": f"jose recorrido {tag}"})
    r.check(
        "Buscar sin tildes ni mayúsculas",
        found.status_code == 200 and found.json()["total"] == 1,
        found.text,
    )
    compact = r.call("GET", "/patients", reception, params={"q": cedula.replace("-", "")})
    r.check(
        "Buscar la cédula sin guiones",
        compact.status_code == 200
        and any(item["id"] == patient_id for item in compact.json()["items"]),
        compact.text,
    )

    print("S3 Agenda")
    room = r.call("POST", "/agenda/rooms", admin, json={"name": f"Recorrido {tag}"})
    r.check("Crear consultorio", room.status_code == 201, room.text)
    blocks = [{"weekday": day, "start": "08:00", "end": "17:00"} for day in range(7)]
    schedule = r.call(
        "PUT", f"/agenda/dentists/{users['doctora']}/schedule", admin, json={"blocks": blocks}
    )
    r.check("Fijar horario de la odontóloga", schedule.status_code == 200, schedule.text)
    day = date.today() + timedelta(days=3)
    start = datetime(day.year, day.month, day.day, 9, 0, tzinfo=PANAMA)
    appointment = {
        "patient_id": patient_id,
        "dentist_id": users["doctora"],
        "room_id": room.json().get("id"),
        "starts_at": start.isoformat(),
        "ends_at": (start + timedelta(minutes=30)).isoformat(),
        "reasons": ["Limpieza dental"],
    }
    first = r.call("POST", "/agenda/appointments", reception, json=appointment)
    r.check("Agendar cita", first.status_code == 201, first.text)
    second = r.call("POST", "/agenda/appointments", reception, json=appointment)
    r.check(
        "La base rechaza la misma hora otra vez",
        second.status_code == 409,
        second.text,
    )
    slots = r.call(
        "GET",
        "/agenda/availability",
        reception,
        params={"dentist_id": users["doctora"], "date": day.isoformat(), "duration_minutes": 30},
    )
    r.check(
        "La disponibilidad ya no ofrece las 9:00",
        slots.status_code == 200
        and all(s["starts_at"][11:16] != "09:00" for s in slots.json()["slots"]),
        slots.text,
    )

    print("S4 Expediente")
    saved = r.call(
        "PUT", f"/clinical/patients/{patient_id}/odontogram", dentist, json={"data": ODONTOGRAM}
    )
    r.check("Guardar odontograma", saved.status_code in (200, 201), saved.text)
    loaded = r.call("GET", f"/clinical/patients/{patient_id}/odontogram", dentist)
    r.check(
        "El odontograma vuelve sin perder símbolos",
        loaded.status_code == 200 and loaded.json().get("data") == saved.json().get("data"),
        loaded.text,
    )
    hidden = r.call("GET", f"/clinical/patients/{patient_id}/odontogram", reception)
    r.check("Recepción no ve el odontograma", hidden.status_code == 403, hidden.status_code)
    evolution = r.call(
        "POST",
        f"/clinical/patients/{patient_id}/evolutions",
        dentist,
        json={
            "findings": "Sarro leve",
            "procedure": "Limpieza dental",
            "instructions": "Cepillado tres veces al día",
            "signature_name": f"Doctora Recorrido {tag}",
            "confirmed": True,
        },
    )
    r.check("Registrar evolución firmada", evolution.status_code == 201, evolution.text)

    print("S5 Imágenes")
    image = r.call(
        "POST",
        f"/patients/{patient_id}/images",
        reception,
        files={"file": ("recorrido.png", PNG, "application/octet-stream")},
        data={"kind": "foto_intraoral"},
    )
    r.check("Subir una imagen", image.status_code == 201, image.text)
    content = r.call(
        "GET", f"/images/{image.json().get('id')}/content", dentist, follow_redirects=True
    )
    r.check(
        "La imagen se descarga sin cambios",
        content.status_code == 200 and content.content == PNG,
        content.status_code,
    )

    print("S6 Finanzas")
    payment_body = {
        "patient_id": patient_id,
        "amount": "45.00",
        "method": "efectivo",
        "concept": "Limpieza dental",
    }
    idempotency = {"Idempotency-Key": f"recorrido-{tag}"}
    payment = r.call("POST", "/payments", reception, json=payment_body, headers=idempotency)
    r.check("Registrar cobro", payment.status_code == 201, payment.text)
    again = r.call("POST", "/payments", reception, json=payment_body, headers=idempotency)
    r.check(
        "El doble clic no cobra dos veces",
        again.status_code == 200 and again.json().get("id") == payment.json().get("id"),
        again.text,
    )
    receipt = r.call("GET", f"/payments/{payment.json().get('id')}/receipt", reception)
    r.check(
        "El comprobante sale en PDF",
        receipt.status_code == 200 and receipt.content[:4] == b"%PDF",
        receipt.headers.get("content-type"),
    )
    voided = r.call(
        "POST", f"/payments/{payment.json().get('id')}/void", admin, json={"reason": "Recorrido"}
    )
    r.check("Anular el cobro de prueba", voided.status_code == 200, voided.text)

    print("S7 Alertas")
    alerts = r.call("GET", "/alerts", reception)
    r.check("Recepción consulta sus alertas", alerts.status_code == 200, alerts.text)

    print("S8 Inventario, reportes y bitácora")
    item = r.call(
        "POST",
        "/inventory/items",
        reception,
        json={
            "sku": f"REC-{tag}",
            "name": f"Guantes recorrido {tag}",
            "category": "bioseguridad",
            "unit": "caja",
            "initial_quantity": "5",
        },
    )
    r.check("Dar de alta un producto con 5 cajas", item.status_code == 201, item.text)
    used = r.call(
        "POST",
        f"/inventory/items/{item.json().get('id')}/movements",
        dentist,
        json={"kind": "salida", "quantity": "2"},
    )
    r.check(
        "Usar 2 cajas deja 3",
        used.status_code == 201 and float(used.json()["item"]["quantity"]) == 3,
        used.text,
    )
    today = date.today().isoformat()
    income = r.call("GET", "/reports/income", admin, params={"from": today, "to": today})
    r.check("Reporte de ingresos", income.status_code == 200, income.text)
    audit = r.call(
        "GET", "/audit-log", admin, params={"entity_type": "patient", "entity_id": patient_id}
    )
    r.check(
        "La bitácora registra el paciente",
        audit.status_code == 200 and len(audit.json()["items"]) >= 1,
        audit.text,
    )

    print("S9 Sesión y bloqueo")
    rotated = r.call("POST", "/auth/refresh", json={"refresh_token": reception_refresh})
    r.check("El refresco rota la sesión", rotated.status_code == 200, rotated.text)
    reused = r.call("POST", "/auth/refresh", json={"refresh_token": reception_refresh})
    r.check("Reusar el refresco viejo se rechaza", reused.status_code == 401, reused.text)
    codes = [
        r.login(f"recepcion.{tag}@recorrido.local", "clave-equivocada-1").status_code
        for _ in range(6)
    ]
    r.check("Seis fallos bloquean la cuenta", codes[-1] == 429, codes)
    locked = r.login(f"recepcion.{tag}@recorrido.local", password)
    r.check(
        "Bloqueada, ni la contraseña correcta entra",
        locked.status_code == 429 and bool(locked.headers.get("retry-after")),
        locked.status_code,
    )
    unlocked = r.call("POST", f"/users/{users['recepcion']}/unlock", admin)
    after = r.login(f"recepcion.{tag}@recorrido.local", password)
    r.check(
        "El administrador la desbloquea",
        unlocked.status_code in (200, 204) and after.status_code == 200,
        (unlocked.status_code, after.status_code),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--url", default="http://127.0.0.1:8001", help="Dirección local de la API")
    parser.add_argument("--email", required=True, help="Correo de un administrador")
    args = parser.parse_args(argv)
    if urlparse(args.url).hostname not in LOCAL_HOSTS:
        print(
            "Solo se corre contra una instalación local (localhost o 127.0.0.1).", file=sys.stderr
        )
        return 2
    password = os.environ.get("ADMIN_PASSWORD")
    if not password:
        print("Indique la contraseña del administrador en ADMIN_PASSWORD.", file=sys.stderr)
        return 2
    with httpx.Client(timeout=30) as client:
        recorrido = Recorrido(client, args.url.rstrip("/") + "/api/v1")
        try:
            run(recorrido, args.email, password)
        except httpx.HTTPError as error:
            recorrido.check("La API responde", False, type(error).__name__)
    failed = [name for name, passed in recorrido.results if not passed]
    print(f"\n{len(recorrido.results) - len(failed)} de {len(recorrido.results)} pasos bien.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
