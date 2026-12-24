import asyncio
import smtplib
import time as clock_time
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta, timezone
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.main import create_app
from app.modules.identity.domain.entities import Role
from app.modules.notifications.application.processor import (
    ClinicInfo,
    OutboxProcessor,
    reminder_text,
)
from app.modules.notifications.composition import make_processor
from app.modules.notifications.domain.alerts import ReminderView
from app.modules.notifications.domain.messages import DeliveryError, RetryPolicy
from app.modules.notifications.infrastructure.smtp import (
    DisabledEmailChannel,
    SmtpEmailChannel,
    build_email_channel,
)
from app.shared.config import Settings
from app.shared.db import create_engine, create_session_factory
from tests.conftest import (
    TEST_DATABASE_URL,
    UserFactory,
    bearer,
    login,
    requires_database,
    run_sql,
)

API = "/api/v1"
PANAMA = timezone(timedelta(hours=-5))


def error_code(response: Any) -> str:
    code: str = response.json()["error"]["code"]
    return code


# ---------------------------------------------------------------- unidades


def test_espera_creciente_con_tope() -> None:
    policy = RetryPolicy(base=timedelta(seconds=30), cap=timedelta(minutes=30))
    assert [policy.delay(n).total_seconds() for n in (1, 2, 3, 4)] == [30, 60, 120, 240]
    assert policy.delay(7) == timedelta(minutes=30)
    assert policy.delay(500) == timedelta(minutes=30)
    assert policy.delay(0) == timedelta(seconds=30)


def test_texto_del_recordatorio_en_hora_de_panama() -> None:
    view = ReminderView(
        appointment_id=uuid4(),
        status="confirmada",
        starts_at=datetime(2026, 12, 14, 14, 30, tzinfo=UTC),
        patient_id=uuid4(),
        patient_first_name="José",
        patient_last_name="Pérez",
        patient_email="jose@example.com",
        dentist_name="Marta Cruz",
    )
    subject, body = reminder_text(view, ClinicInfo("Clínica Sonrisa", "200-0000", "America/Panama"))
    assert subject == "Recordatorio de su cita en Clínica Sonrisa"
    assert "Hola José:" in body
    assert "el lunes 14 de diciembre a las 09:30 con Marta Cruz" in body
    assert "avísenos al 200-0000." in body
    _, without_phone = reminder_text(view, ClinicInfo("C", None, "America/Panama"))
    assert "avísenos." in without_phone


class FakeSMTP:
    instances: list["FakeSMTP"] = []
    fail_with: BaseException | None = None

    def __init__(self, host: str, port: int, timeout: float, **kwargs: Any) -> None:
        if FakeSMTP.fail_with is not None:
            raise FakeSMTP.fail_with
        self.host, self.port, self.kwargs = host, port, kwargs
        self.calls: list[str] = []
        self.sent: list[Any] = []
        FakeSMTP.instances.append(self)

    def __enter__(self) -> "FakeSMTP":
        return self

    def __exit__(self, *args: object) -> None:
        self.calls.append("quit")

    def starttls(self, context: Any) -> None:
        self.calls.append("starttls")

    def login(self, user: str, password: str) -> None:
        self.calls.append(f"login:{user}")

    def send_message(self, message: Any) -> None:
        self.sent.append(message)


@pytest.fixture
def fake_smtp(monkeypatch: pytest.MonkeyPatch) -> Iterator[type[FakeSMTP]]:
    FakeSMTP.instances = []
    FakeSMTP.fail_with = None
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTP)
    yield FakeSMTP


def test_smtp_envia_con_starttls_y_login(fake_smtp: type[FakeSMTP]) -> None:
    channel = SmtpEmailChannel(
        "smtp.example.com", 587, "citas@clinica.com", username="citas", password="clave"
    )
    asyncio.run(channel.send("jose@example.com", "Asunto", "Cuerpo"))
    server = fake_smtp.instances[0]
    assert server.calls == ["starttls", "login:citas", "quit"]
    message = server.sent[0]
    assert message["To"] == "jose@example.com" and message["From"] == "citas@clinica.com"
    assert "@clinica.com>" in message["Message-ID"]

    ssl_channel = SmtpEmailChannel("smtp.example.com", 465, "a@b.co", use_ssl=True)
    asyncio.run(ssl_channel.send("x@y.co", "A", "B"))
    assert fake_smtp.instances[1].calls == ["quit"]
    assert "context" in fake_smtp.instances[1].kwargs


@pytest.mark.parametrize(
    ("error", "code", "transient"),
    [
        (OSError("sin red"), "smtp_unreachable", True),
        (smtplib.SMTPServerDisconnected("cortado"), "smtp_unreachable", True),
        (smtplib.SMTPRecipientsRefused({}), "smtp_recipient_refused", False),
        (smtplib.SMTPAuthenticationError(535, b"no"), "smtp_auth_failed", True),
        (smtplib.SMTPResponseException(451, b"luego"), "smtp_451", True),
        (smtplib.SMTPResponseException(550, b"no existe"), "smtp_550", False),
    ],
)
def test_smtp_clasifica_los_fallos(
    fake_smtp: type[FakeSMTP], error: BaseException, code: str, transient: bool
) -> None:
    fake_smtp.fail_with = error
    channel = SmtpEmailChannel("smtp.example.com", 587, "a@b.co")
    with pytest.raises(DeliveryError) as caught:
        asyncio.run(channel.send("x@y.co", "A", "B"))
    assert caught.value.code == code and caught.value.transient is transient


def test_correo_apagado_sin_smtp(settings: Settings) -> None:
    assert isinstance(build_email_channel(settings), DisabledEmailChannel)
    with pytest.raises(DeliveryError):
        asyncio.run(DisabledEmailChannel().send("a@b.co", "A", "B"))
    configured = settings.model_copy(
        update={
            "smtp_host": "smtp.example.com",
            "smtp_from": "a@b.co",
            "smtp_password": SecretStr("clave"),
            "smtp_username": "a",
        }
    )
    assert isinstance(build_email_channel(configured), SmtpEmailChannel)


# ---------------------------------------------------------------- worker con base


@dataclass
class FakeClock:
    current: datetime = field(default_factory=lambda: datetime.now(UTC))

    def now(self) -> datetime:
        return self.current

    def advance(self, **kwargs: float) -> None:
        self.current += timedelta(**kwargs)


@dataclass
class FakeEmail:
    up: bool = True
    permanent: bool = False
    enabled: bool = True
    sent: list[tuple[str, str, str]] = field(default_factory=list)

    async def send(self, to: str, subject: str, body: str) -> None:
        await asyncio.sleep(0.005)
        if self.permanent:
            raise DeliveryError("smtp_recipient_refused", transient=False)
        if not self.up:
            raise DeliveryError("smtp_unreachable", transient=True)
        self.sent.append((to, subject, body))


def process(
    settings: Settings, email: FakeEmail, clock: FakeClock, *, workers: int = 1, limit: int = 1
) -> list[Any]:
    """Corre ``workers`` procesadores a la vez sobre la base de pruebas."""
    assert TEST_DATABASE_URL is not None

    async def run() -> list[Any]:
        engine = create_engine(TEST_DATABASE_URL)
        try:
            processors: list[OutboxProcessor] = [
                make_processor(settings, create_session_factory(engine), email=email, clock=clock)
                for _ in range(workers)
            ]
            return list(await asyncio.gather(*(p.run_batch(limit) for p in processors)))
        finally:
            await engine.dispose()

    return asyncio.run(run())


def outbox() -> list[tuple[Any, ...]]:
    return run_sql(
        "SELECT status, attempts, last_error, result, available_at, kind "
        "FROM notification_outbox ORDER BY created_at"
    )


@dataclass
class Consultorio:
    client: TestClient
    admin: dict[str, str]
    reception: dict[str, str]
    dentist_id: str
    settings: Settings

    def patient(self, cedula: str, email: str | None = "jose@example.com") -> str:
        body: dict[str, Any] = {
            "cedula": cedula,
            "first_name": "José",
            "last_name": "Pérez",
            "birth_date": "1990-05-12",
        }
        if email:
            body["email"] = email
        response = self.client.post(f"{API}/patients", json=body, headers=self.reception)
        assert response.status_code == 201, response.text
        patient_id: str = response.json()["patient"]["id"]
        return patient_id

    def appointment(self, patient_id: str, *, days: int = 3, hour: int = 9) -> str:
        day = datetime.now(PANAMA).date() + timedelta(days=days)
        start = datetime.combine(day, time(hour), tzinfo=PANAMA)
        response = self.client.post(
            f"{API}/agenda/appointments",
            json={
                "patient_id": patient_id,
                "dentist_id": self.dentist_id,
                "starts_at": start.isoformat(),
                "ends_at": (start + timedelta(minutes=30)).isoformat(),
                "reasons": ["Control"],
            },
            headers=self.reception,
        )
        assert response.status_code == 201, response.text
        appointment_id: str = response.json()["id"]
        return appointment_id


@pytest.fixture
def consultorio(client: TestClient, make_user: UserFactory, settings: Settings) -> Consultorio:
    make_user()
    admin = bearer(login(client))
    make_user("recepcion@example.com", roles=(Role.RECEPCION,))
    dentist = make_user("doctora@example.com", roles=(Role.ODONTOLOGO,), full_name="Marta Cruz")
    return Consultorio(
        client=client,
        admin=admin,
        reception=bearer(login(client, "recepcion@example.com")),
        dentist_id=str(dentist.id),
        settings=settings,
    )


def due_clock() -> FakeClock:
    """Inicio del día de las citas (a 3 días): sus recordatorios (24 h antes) ya tocan."""
    day = datetime.now(PANAMA).date() + timedelta(days=3)
    return FakeClock(datetime.combine(day, time(0, 1), tzinfo=PANAMA).astimezone(UTC))


@requires_database
def test_correo_falla_sin_internet_y_sale_al_volver(consultorio: Consultorio) -> None:
    """Criterio de S7: un correo falla sin internet y sale solo al volver."""
    consultorio.appointment(consultorio.patient("8-1-1"))
    email = FakeEmail(up=False)
    clock = due_clock()

    process(consultorio.settings, email, clock)
    status, attempts, last_error, result, available_at, _ = outbox()[0]
    assert (status, attempts, last_error) == ("failed", 1, "smtp_unreachable")
    assert result == {"in_app": "ok", "email": "smtp_unreachable"}
    assert available_at == clock.now() + timedelta(seconds=30)
    assert run_sql("SELECT count(*) FROM staff_alerts") == [(1,)]

    # Antes de la espera no se reintenta.
    assert process(consultorio.settings, email, clock)[0].processed == 0

    # Vuelve internet: sale solo en el siguiente ciclo, sin intervención.
    email.up = True
    clock.advance(seconds=31)
    assert process(consultorio.settings, email, clock)[0].by_status == {"sent": 1}
    status, attempts, last_error, result, _, _ = outbox()[0]
    assert (status, attempts, last_error) == ("sent", 2, None)
    assert result == {"in_app": "ok", "email": "ok"}
    assert len(email.sent) == 1 and email.sent[0][0] == "jose@example.com"
    assert "Hola José" in email.sent[0][2]
    assert run_sql("SELECT count(*) FROM staff_alerts") == [(1,)], "la alerta no se duplica"
    audit = run_sql("SELECT action, details FROM audit_log WHERE action LIKE 'notification%'")
    assert audit == [("notification_sent", {"kind": "appointment_reminder"})]


@requires_database
def test_sin_correo_o_sin_smtp_solo_alerta_en_pantalla(consultorio: Consultorio) -> None:
    consultorio.appointment(consultorio.patient("8-1-1", email=None))
    process(consultorio.settings, FakeEmail(), due_clock())
    assert outbox()[0][:4] == ("sent", 1, None, {"in_app": "ok", "email": "skipped_no_address"})

    consultorio.appointment(consultorio.patient("8-2-2"), hour=11)
    process(consultorio.settings, FakeEmail(enabled=False), due_clock())
    assert outbox()[1][3] == {"in_app": "ok", "email": "skipped_disabled"}


@requires_database
def test_cita_cancelada_vencida_o_correo_rechazado(consultorio: Consultorio) -> None:
    patient = consultorio.patient("8-1-1")
    cancelled = consultorio.appointment(patient)
    run_sql(
        "UPDATE appointments SET status = 'cancelada', cancel_reason = 'x' WHERE id = :id",
        id=cancelled,
    )
    process(consultorio.settings, FakeEmail(), due_clock())
    assert outbox()[0][:3] == ("cancelled", 1, "appointment_inactive")

    consultorio.appointment(patient, hour=11)
    late = due_clock()
    late.advance(days=1)
    process(consultorio.settings, FakeEmail(), late)
    assert outbox()[1][:3] == ("dead", 1, "expired")

    consultorio.appointment(patient, hour=14)
    email = FakeEmail(permanent=True)
    process(consultorio.settings, email, due_clock())
    assert outbox()[2][:3] == ("dead", 1, "smtp_recipient_refused")

    kinds = run_sql("SELECT kind FROM staff_alerts ORDER BY created_at")
    assert sorted(k for (k,) in kinds) == [
        "appointment_reminder",
        "notification_failed",
        "notification_failed",
    ]
    dead = run_sql("SELECT details FROM audit_log WHERE action = 'notification_dead'")
    assert {d["error"] for (d,) in dead} == {"expired", "smtp_recipient_refused"}


@requires_database
def test_paciente_borrado_no_recibe_recordatorio(consultorio: Consultorio) -> None:
    patient = consultorio.patient("8-1-1")
    consultorio.appointment(patient)
    response = consultorio.client.delete(f"{API}/patients/{patient}", headers=consultorio.admin)
    assert response.status_code == 204, response.text
    email = FakeEmail()
    process(consultorio.settings, email, due_clock())
    assert outbox()[0][:3] == ("cancelled", 1, "patient_deleted")
    assert email.sent == []
    assert run_sql("SELECT count(*) FROM staff_alerts") == [(0,)]


@requires_database
def test_agota_los_intentos_y_queda_muerto(consultorio: Consultorio) -> None:
    consultorio.appointment(consultorio.patient("8-1-1"))
    settings = consultorio.settings.model_copy(update={"notification_max_attempts": 2})
    email = FakeEmail(up=False)
    clock = due_clock()
    process(settings, email, clock)
    clock.advance(minutes=5)
    process(settings, email, clock)
    assert outbox()[0][:3] == ("dead", 2, "smtp_unreachable")
    assert run_sql("SELECT kind FROM staff_alerts ORDER BY kind") == [
        ("appointment_reminder",),
        ("notification_failed",),
    ]


@requires_database
def test_dos_workers_no_envian_el_mismo_mensaje(consultorio: Consultorio) -> None:
    for index in range(10):
        consultorio.appointment(consultorio.patient(f"8-1-{index}"), hour=8 + index)
    email = FakeEmail()
    results = process(consultorio.settings, email, due_clock(), workers=3, limit=10)
    assert sum(r.processed for r in results) == 10
    assert len(email.sent) == 10
    assert run_sql("SELECT status, count(*) FROM notification_outbox GROUP BY status") == [
        ("sent", 10)
    ]
    assert run_sql("SELECT count(*) FROM staff_alerts") == [(10,)]


@requires_database
def test_tipo_desconocido_queda_muerto(consultorio: Consultorio) -> None:
    run_sql(
        "INSERT INTO notification_outbox (id, kind, aggregate_type, aggregate_id, available_at) "
        "VALUES (:id, 'otro', 'x', :agg, now() - interval '1 minute')",
        id=uuid4(),
        agg=uuid4(),
    )
    process(consultorio.settings, FakeEmail(), FakeClock())
    assert outbox()[0][:3] == ("dead", 1, "unknown_kind")


@requires_database
def test_alertas_en_pantalla_y_cola_por_api(
    consultorio: Consultorio, make_user: UserFactory
) -> None:
    client = consultorio.client
    consultorio.appointment(consultorio.patient("8-1-1"))
    process(consultorio.settings, FakeEmail(up=False), due_clock())

    alerts = client.get(f"{API}/alerts", headers=consultorio.reception).json()
    assert alerts["unread"] == 1
    item = alerts["items"][0]
    assert item["kind"] == "appointment_reminder"
    assert item["message"].startswith("Recordatorio: cita de José Pérez el ")
    assert item["message"].endswith(" 09:00 con Marta Cruz.")
    assert item["appointment"]["patient_name"] == "José Pérez"

    read = client.post(f"{API}/alerts/{item['id']}/read", headers=consultorio.reception)
    assert read.status_code == 204
    assert client.get(f"{API}/alerts?unread=true", headers=consultorio.reception).json() == {
        "unread": 0,
        "items": [],
    }
    missing = client.post(f"{API}/alerts/{uuid4()}/read", headers=consultorio.reception)
    assert missing.status_code == 404 and error_code(missing) == "alert_not_found"
    marked = client.post(f"{API}/alerts/read-all", headers=consultorio.reception)
    assert marked.json() == {"marked": 0}

    assert client.get(f"{API}/notifications", headers=consultorio.reception).status_code == 403
    queue = client.get(f"{API}/notifications", headers=consultorio.admin).json()
    assert queue["counts"] == {"failed": 1}
    message = queue["items"][0]
    assert message["status"] == "failed" and "payload" not in message
    failed_only = client.get(f"{API}/notifications?status=sent", headers=consultorio.admin)
    assert failed_only.json()["items"] == []

    retried = client.post(f"{API}/notifications/{message['id']}/retry", headers=consultorio.admin)
    assert retried.status_code == 200
    assert retried.json()["status"] == "pending" and retried.json()["attempts"] == 0
    again = client.post(f"{API}/notifications/{message['id']}/retry", headers=consultorio.admin)
    assert again.status_code == 409 and error_code(again) == "notification_not_retryable"
    gone = client.post(f"{API}/notifications/{uuid4()}/retry", headers=consultorio.admin)
    assert gone.status_code == 404
    assert run_sql("SELECT count(*) FROM audit_log WHERE action = 'notification_requeued'") == [
        (1,)
    ]

    make_user("soporte@example.com", roles=(Role.SOPORTE,))
    support = bearer(login(client, "soporte@example.com"))
    assert client.get(f"{API}/alerts", headers=support).status_code == 403


@requires_database
def test_correo_de_prueba(consultorio: Consultorio) -> None:
    not_configured = consultorio.client.post(
        f"{API}/notifications/test-email", json={"to": "yo@example.com"}, headers=consultorio.admin
    )
    assert not_configured.status_code == 409
    assert error_code(not_configured) == "email_not_configured"

    configured = consultorio.settings.model_copy(
        update={"smtp_host": "smtp.example.com", "smtp_from": "citas@example.com"}
    )
    with TestClient(create_app(configured)) as client:
        headers = bearer(login(client))
        bad = client.post(
            f"{API}/notifications/test-email", json={"to": "no-es-correo"}, headers=headers
        )
        assert bad.status_code == 422
        queued = client.post(
            f"{API}/notifications/test-email", json={"to": "yo@example.com"}, headers=headers
        )
        assert queued.status_code == 202

    email = FakeEmail()
    process(configured, email, FakeClock())
    assert email.sent[0][0] == "yo@example.com" and "Prueba de correo" in email.sent[0][1]
    assert outbox()[0][:2] == ("sent", 1)

    # Si el SMTP se apaga después de encolar, la prueba queda muerta con el motivo.
    with TestClient(create_app(configured)) as client:
        client.post(
            f"{API}/notifications/test-email",
            json={"to": "yo@example.com"},
            headers=bearer(login(client)),
        )
    process(configured, FakeEmail(enabled=False), FakeClock())
    assert outbox()[1][:3] == ("dead", 1, "email_disabled")


@requires_database
def test_la_api_puede_procesar_la_cola(consultorio: Consultorio) -> None:
    """``WORKER_IN_API``: para la nube sin proceso worker."""
    consultorio.appointment(consultorio.patient("8-1-1", email=None), days=1)
    run_sql("UPDATE notification_outbox SET available_at = now()")
    settings = consultorio.settings.model_copy(
        update={"worker_in_api": True, "worker_poll_seconds": 0.05}
    )
    with TestClient(create_app(settings)) as client:
        headers = bearer(login(client, "recepcion@example.com"))
        deadline = clock_time.monotonic() + 5
        while clock_time.monotonic() < deadline:
            if client.get(f"{API}/alerts", headers=headers).json()["unread"] == 1:
                break
            clock_time.sleep(0.05)
        else:  # pragma: no cover - solo si falla
            pytest.fail("la API no procesó la cola")
    assert outbox()[0][0] == "sent"


@requires_database
def test_correo_de_prueba_que_no_sale(consultorio: Consultorio) -> None:
    """Un correo de prueba que el servidor no acepta sigue las mismas reglas que un
    recordatorio: si el fallo es pasajero se reintenta; si no, queda muerto con alerta."""
    configured = consultorio.settings.model_copy(
        update={"smtp_host": "smtp.example.com", "smtp_from": "citas@example.com"}
    )

    def queue() -> None:
        with TestClient(create_app(configured)) as client:
            response = client.post(
                f"{API}/notifications/test-email",
                json={"to": "yo@example.com"},
                headers=bearer(login(client)),
            )
            assert response.status_code == 202

    queue()
    process(configured, FakeEmail(up=False), FakeClock())
    status, attempts, last_error, result, available_at, kind = outbox()[0]
    assert (status, attempts, last_error, kind) == ("failed", 1, "smtp_unreachable", "test_email")
    assert result == {"email": "smtp_unreachable"}
    assert available_at > FakeClock().now()
    assert run_sql("SELECT count(*) FROM staff_alerts") == [(0,)]

    queue()
    process(configured, FakeEmail(permanent=True), FakeClock())
    assert outbox()[1][:3] == ("dead", 1, "smtp_recipient_refused")
    assert run_sql("SELECT kind FROM staff_alerts") == [("notification_failed",)]
