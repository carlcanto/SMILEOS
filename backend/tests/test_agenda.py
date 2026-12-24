import asyncio
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.modules.agenda.composition import make_create_appointment
from app.modules.agenda.domain.entities import (
    Appointment,
    ScheduleBlock,
    free_slots,
    validate_period,
    validate_schedule,
)
from app.modules.identity.domain.entities import Role
from app.shared.db import create_engine, create_session_factory
from app.shared.domain import DomainError, RequestContext
from tests.conftest import TEST_DATABASE_URL, UserFactory, bearer, login, requires_database, run_sql

API = "/api/v1/agenda"
PANAMA = timezone(timedelta(hours=-5))


def next_monday(weeks_ahead: int = 1) -> date:
    today = datetime.now(PANAMA).date()
    return today + timedelta(days=(7 - today.weekday()) + 7 * (weeks_ahead - 1))


def at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=PANAMA)


def iso(moment: datetime) -> str:
    return moment.isoformat()


@dataclass
class Agenda:
    client: TestClient
    admin: dict[str, str]
    reception: dict[str, str]
    dentist_id: str
    patient_id: str
    day: date

    def body(self, start: datetime, minutes: int = 30, **overrides: Any) -> dict[str, Any]:
        body: dict[str, Any] = {
            "patient_id": self.patient_id,
            "dentist_id": self.dentist_id,
            "starts_at": iso(start),
            "ends_at": iso(start + timedelta(minutes=minutes)),
            "reasons": ["Limpieza dental"],
            "treatment_type": "Profilaxis",
            "description": "",
        }
        body.update(overrides)
        return body

    def book(self, start: datetime, minutes: int = 30, **overrides: Any) -> dict[str, Any]:
        response = self.client.post(
            f"{API}/appointments",
            json=self.body(start, minutes, **overrides),
            headers=self.reception,
        )
        assert response.status_code == 201, response.text
        result: dict[str, Any] = response.json()
        return result

    def new_patient(self, cedula: str) -> str:
        response = self.client.post(
            "/api/v1/patients",
            json={
                "cedula": cedula,
                "first_name": "Ana",
                "last_name": "Gómez",
                "birth_date": "1985-01-20",
            },
            headers=self.reception,
        )
        assert response.status_code == 201, response.text
        patient_id: str = response.json()["patient"]["id"]
        return patient_id

    def new_dentist(self, make_user: UserFactory, email: str) -> str:
        return str(make_user(email, roles=(Role.ODONTOLOGO,), full_name="Laura Ríos").id)


@pytest.fixture
def agenda(client: TestClient, make_user: UserFactory) -> Agenda:
    make_user()
    admin = bearer(login(client))
    make_user("recepcion@example.com", roles=(Role.RECEPCION,))
    reception = bearer(login(client, "recepcion@example.com"))
    dentist = make_user("doctora@example.com", roles=(Role.ODONTOLOGO,), full_name="Marta Cruz")
    response = client.post(
        "/api/v1/patients",
        json={
            "cedula": "8-123-456",
            "first_name": "José",
            "last_name": "Pérez",
            "birth_date": "1990-05-12",
            "phone": "6000-1234",
        },
        headers=reception,
    )
    assert response.status_code == 201, response.text
    return Agenda(
        client=client,
        admin=admin,
        reception=reception,
        dentist_id=str(dentist.id),
        patient_id=response.json()["patient"]["id"],
        day=next_monday(),
    )


def outbox(appointment_id: str) -> list[tuple[Any, ...]]:
    return run_sql(
        "SELECT status, available_at, payload, kind FROM notification_outbox "
        "WHERE aggregate_id = :id ORDER BY created_at",
        id=appointment_id,
    )


def audit(action: str) -> list[tuple[Any, ...]]:
    return run_sql(
        "SELECT entity_id, details FROM audit_log WHERE action = :action ORDER BY occurred_at",
        action=action,
    )


def error_code(response: Any) -> str:
    code: str = response.json()["error"]["code"]
    return code


# --- reglas puras del dominio ---


def test_el_horario_no_admite_bloques_solapados_ni_invertidos() -> None:
    validate_schedule([ScheduleBlock(0, time(8), time(12)), ScheduleBlock(0, time(14), time(18))])
    with pytest.raises(DomainError) as solapados:
        validate_schedule(
            [ScheduleBlock(1, time(8), time(12)), ScheduleBlock(1, time(11), time(13))]
        )
    assert solapados.value.code == "invalid_schedule"
    with pytest.raises(DomainError):
        validate_schedule([ScheduleBlock(2, time(12), time(8))])
    with pytest.raises(DomainError):
        validate_schedule([ScheduleBlock(7, time(8), time(9))])


def test_el_periodo_va_en_pasos_de_cinco_minutos_y_con_zona_horaria() -> None:
    start = datetime(2027, 1, 4, 9, 0, tzinfo=UTC)
    validate_period(start, start + timedelta(minutes=30))
    for end in (start, start + timedelta(minutes=7), start + timedelta(hours=9)):
        with pytest.raises(DomainError):
            validate_period(start, end)
    with pytest.raises(DomainError):
        validate_period(start.replace(tzinfo=None), start.replace(tzinfo=None) + timedelta(hours=1))


def test_los_huecos_respetan_horario_citas_y_hora_actual() -> None:
    day = date(2027, 1, 4)  # lunes
    blocks = [ScheduleBlock(0, time(8), time(10)), ScheduleBlock(2, time(8), time(10))]
    busy = [(at(day, 8, 30), at(day, 9, 0))]
    slots = free_slots(day, PANAMA, blocks, busy, timedelta(minutes=30), at(day, 8, 0))
    assert [s.time() for s, _ in slots] == [time(8), time(9), time(9, 30)]
    later = free_slots(day, PANAMA, blocks, busy, timedelta(minutes=30), at(day, 9, 10))
    assert [s.time() for s, _ in later] == [time(9, 30)]
    assert (
        free_slots(day + timedelta(days=1), PANAMA, blocks, [], timedelta(hours=1), at(day, 0))
        == []
    )


# --- acceso ---


@requires_database
def test_sin_sesion_o_con_rol_soporte_no_hay_agenda(
    client: TestClient, make_user: UserFactory
) -> None:
    assert client.get(f"{API}/rooms").status_code == 401
    make_user("soporte@example.com", roles=(Role.SOPORTE,))
    headers = bearer(login(client, "soporte@example.com"))
    response = client.get(
        f"{API}/appointments",
        params={"from": "2027-01-01T00:00:00Z", "to": "2027-01-02T00:00:00Z"},
        headers=headers,
    )
    assert response.status_code == 403


# --- consultorios y horarios ---


@requires_database
def test_consultorios_los_administra_el_administrador(agenda: Agenda) -> None:
    client = agenda.client
    assert (
        client.post(f"{API}/rooms", json={"name": "Sillón 1"}, headers=agenda.reception).status_code
        == 403
    )
    created = client.post(f"{API}/rooms", json={"name": " Sillón 1 "}, headers=agenda.admin)
    assert created.status_code == 201
    room = created.json()
    assert room["name"] == "Sillón 1" and room["active"] is True
    for name in ("Sillón 1", "SILLÓN 1", "sillón 1"):
        duplicate = client.post(f"{API}/rooms", json={"name": name}, headers=agenda.admin)
        assert duplicate.status_code == 409 and error_code(duplicate) == "room_name_exists", name
    patched = client.patch(
        f"{API}/rooms/{room['id']}", json={"active": False}, headers=agenda.admin
    )
    assert patched.json()["active"] is False
    assert client.get(f"{API}/rooms", headers=agenda.reception).json() == []
    all_rooms = client.get(f"{API}/rooms", params={"include_inactive": True}, headers=agenda.admin)
    assert [r["name"] for r in all_rooms.json()] == ["Sillón 1"]
    missing = client.patch(f"{API}/rooms/{uuid4()}", json={"name": "X"}, headers=agenda.admin)
    assert missing.status_code == 404
    # Un consultorio inactivo no recibe citas.
    response = client.post(
        f"{API}/appointments",
        json=agenda.body(at(agenda.day, 9), room_id=room["id"]),
        headers=agenda.reception,
    )
    assert response.status_code == 404 and error_code(response) == "room_not_found"
    assert [row[1] for row in audit("room_updated")] == [{"fields": ["active"]}]


@requires_database
def test_horario_semanal_del_odontologo(agenda: Agenda) -> None:
    client = agenda.client
    url = f"{API}/dentists/{agenda.dentist_id}/schedule"
    blocks = [
        {"weekday": 2, "start": "14:00", "end": "18:00"},
        {"weekday": 0, "start": "08:00", "end": "12:00"},
    ]
    assert client.put(url, json={"blocks": blocks}, headers=agenda.reception).status_code == 403
    saved = client.put(url, json={"blocks": blocks}, headers=agenda.admin)
    assert saved.status_code == 200
    assert [b["weekday"] for b in saved.json()["blocks"]] == [0, 2]
    assert client.get(url, headers=agenda.reception).json() == saved.json()
    overlap = blocks + [{"weekday": 0, "start": "11:00", "end": "13:00"}]
    response = client.put(url, json={"blocks": overlap}, headers=agenda.admin)
    assert response.status_code == 422 and error_code(response) == "invalid_schedule"
    # Reemplazar con una lista vacía deja al odontólogo sin horario.
    assert client.put(url, json={"blocks": []}, headers=agenda.admin).json()["blocks"] == []
    not_dentist = client.get(f"{API}/dentists/{uuid4()}/schedule", headers=agenda.admin)
    assert not_dentist.status_code == 404 and error_code(not_dentist) == "dentist_not_found"
    unknown = client.put(
        f"{API}/dentists/{uuid4()}/schedule", json={"blocks": blocks}, headers=agenda.admin
    )
    assert unknown.status_code == 404 and error_code(unknown) == "dentist_not_found"


@requires_database
def test_disponibilidad_segun_horario_y_citas(agenda: Agenda) -> None:
    client = agenda.client
    client.put(
        f"{API}/dentists/{agenda.dentist_id}/schedule",
        json={"blocks": [{"weekday": 0, "start": "08:00", "end": "10:00"}]},
        headers=agenda.admin,
    )
    agenda.book(at(agenda.day, 9))
    response = client.get(
        f"{API}/availability",
        params={"dentist_id": agenda.dentist_id, "date": agenda.day.isoformat()},
        headers=agenda.reception,
    )
    assert response.status_code == 200
    starts = [
        datetime.fromisoformat(s["starts_at"]).astimezone(PANAMA).time()
        for s in response.json()["slots"]
    ]
    assert starts == [time(8), time(8, 30), time(9, 30)]
    tuesday = client.get(
        f"{API}/availability",
        params={
            "dentist_id": agenda.dentist_id,
            "date": (agenda.day + timedelta(days=1)).isoformat(),
        },
        headers=agenda.reception,
    )
    assert tuesday.json()["slots"] == []
    bad = client.get(
        f"{API}/availability",
        params={
            "dentist_id": agenda.dentist_id,
            "date": agenda.day.isoformat(),
            "duration_minutes": 7,
        },
        headers=agenda.reception,
    )
    assert bad.status_code == 422
    unknown = client.get(
        f"{API}/availability",
        params={"dentist_id": str(uuid4()), "date": agenda.day.isoformat()},
        headers=agenda.reception,
    )
    assert unknown.status_code == 404 and error_code(unknown) == "dentist_not_found"


# --- crear citas ---


@requires_database
def test_una_cita_deja_su_recordatorio_y_su_auditoria(agenda: Agenda) -> None:
    start = at(agenda.day, 9)
    appointment = agenda.book(start)
    assert appointment["status"] == "confirmada"
    assert appointment["patient"]["full_name"] == "José Pérez"
    assert appointment["patient"]["record_number"] == 1
    assert appointment["dentist"] == {"id": agenda.dentist_id, "full_name": "Marta Cruz"}
    assert appointment["room"] is None
    assert appointment["description"] is None
    rows = outbox(appointment["id"])
    assert len(rows) == 1
    status, available_at, payload, kind = rows[0]
    assert (status, kind) == ("pending", "appointment_reminder")
    assert available_at == start - timedelta(hours=24)
    # La cola guarda solo el identificador: los datos se leen al enviar.
    assert payload == {"appointment_id": appointment["id"]}
    assert audit("appointment_created") == [(appointment["id"], {"status": "confirmada"})]
    fetched = agenda.client.get(f"{API}/appointments/{appointment['id']}", headers=agenda.reception)
    assert fetched.json() == appointment


@requires_database
def test_el_recordatorio_de_una_cita_cercana_sale_de_inmediato(agenda: Agenda) -> None:
    now = datetime.now(UTC)
    soon = (now + timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)
    appointment = agenda.book(soon, status="pendiente")
    assert appointment["status"] == "pendiente"
    (row,) = outbox(appointment["id"])
    assert now - timedelta(minutes=1) < row[1] <= datetime.now(UTC)


@requires_database
def test_la_base_rechaza_el_solape_del_odontologo(agenda: Agenda) -> None:
    first = agenda.book(at(agenda.day, 9), minutes=60)
    patient = agenda.new_patient("8-222-333")
    response = agenda.client.post(
        f"{API}/appointments",
        json=agenda.body(at(agenda.day, 9, 30), patient_id=patient),
        headers=agenda.reception,
    )
    assert response.status_code == 409
    assert error_code(response) == "dentist_busy"
    # Nada a medias: ni cita, ni recordatorio, ni auditoría de la cita rechazada.
    assert run_sql("SELECT count(*) FROM appointments") == [(1,)]
    assert run_sql("SELECT count(*) FROM notification_outbox") == [(1,)]
    assert len(audit("appointment_created")) == 1
    # Los intervalos son [inicio, fin): puede empezar justo cuando termina la otra.
    agenda.book(at(agenda.day, 10), patient_id=patient)
    assert first["status"] == "confirmada"


@requires_database
def test_consultorio_y_paciente_tampoco_se_duplican(agenda: Agenda, make_user: UserFactory) -> None:
    client = agenda.client
    room = client.post(f"{API}/rooms", json={"name": "Sillón 1"}, headers=agenda.admin).json()
    agenda.book(at(agenda.day, 9), room_id=room["id"])
    other_dentist = agenda.new_dentist(make_user, "otro@example.com")
    other_patient = agenda.new_patient("8-222-333")
    same_room = client.post(
        f"{API}/appointments",
        json=agenda.body(
            at(agenda.day, 9),
            dentist_id=other_dentist,
            patient_id=other_patient,
            room_id=room["id"],
        ),
        headers=agenda.reception,
    )
    assert same_room.status_code == 409 and error_code(same_room) == "room_busy"
    same_patient = client.post(
        f"{API}/appointments",
        json=agenda.body(at(agenda.day, 9, 15), dentist_id=other_dentist),
        headers=agenda.reception,
    )
    assert same_patient.status_code == 409 and error_code(same_patient) == "patient_busy"
    # Otro odontólogo, otro paciente y sin consultorio: sí cabe a la misma hora.
    ok = agenda.book(at(agenda.day, 9), dentist_id=other_dentist, patient_id=other_patient)
    assert ok["dentist"]["full_name"] == "Laura Ríos"


@requires_database
def test_dos_recepcionistas_a_la_vez_solo_una_agenda(agenda: Agenda) -> None:
    """Criterio de S3: dos citas simultáneas son rechazadas por la base de datos."""
    assert TEST_DATABASE_URL is not None
    other_patient = UUID(agenda.new_patient("8-222-333"))
    start = at(agenda.day, 11)

    async def race() -> list[Any]:
        engine = create_engine(TEST_DATABASE_URL)
        factory = create_session_factory(engine)

        async def attempt(patient_id: UUID) -> Any:
            async with factory() as session:
                appointment = Appointment(
                    patient_id=patient_id,
                    dentist_id=UUID(agenda.dentist_id),
                    starts_at=start,
                    ends_at=start + timedelta(minutes=45),
                    created_by=None,
                    reasons=["Dolor dental"],
                )
                use_case = make_create_appointment(session)
                return await use_case.execute(None, appointment, RequestContext())  # type: ignore[arg-type]

        try:
            results = await asyncio.gather(
                attempt(UUID(agenda.patient_id)), attempt(other_patient), return_exceptions=True
            )
            return list(results)
        finally:
            await engine.dispose()

    results = asyncio.run(race())
    errors = [r for r in results if isinstance(r, DomainError)]
    assert len(errors) == 1 and errors[0].code == "dentist_busy"
    assert run_sql("SELECT count(*) FROM appointments") == [(1,)]
    assert run_sql("SELECT count(*) FROM notification_outbox") == [(1,)]


@requires_database
def test_la_restriccion_vale_aunque_se_escriba_directo_en_la_base(agenda: Agenda) -> None:
    agenda.book(at(agenda.day, 9))
    with pytest.raises(Exception, match="ex_appointments_dentist_overlap"):
        run_sql(
            "INSERT INTO appointments (id, patient_id, dentist_id, starts_at, ends_at, status) "
            "VALUES (gen_random_uuid(), :p, :d, :s, :e, 'pendiente')",
            p=agenda.new_patient("8-222-333"),
            d=agenda.dentist_id,
            s=at(agenda.day, 9, 15),
            e=at(agenda.day, 9, 45),
        )


@pytest.mark.parametrize(
    ("overrides", "minutes", "field_or_code"),
    [
        ({"reasons": []}, 30, "required_field"),
        ({"reasons": ["Otro"]}, 30, "required_field"),
        ({"reasons": ["Dolor dental", "Dolor dental"]}, 30, "invalid_reasons"),
        ({}, 0, "invalid_period"),
        ({}, 7, "invalid_period"),
        ({"status": "atendida"}, 30, "status"),
        ({"starts_at": "2027-01-04T09:00:00"}, 30, "starts_at"),
        ({"treatment_type": "x" * 121}, 30, "treatment_type"),
    ],
)
@requires_database
def test_validaciones_de_la_cita(
    agenda: Agenda, overrides: dict[str, Any], minutes: int, field_or_code: str
) -> None:
    response = agenda.client.post(
        f"{API}/appointments",
        json=agenda.body(at(agenda.day, 9), minutes, **overrides),
        headers=agenda.reception,
    )
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    if error["code"] == "validation_error":
        assert any(field_or_code in ".".join(map(str, d["loc"])) for d in error["details"])
        assert "x" * 121 not in response.text
    else:
        assert error["code"] == field_or_code


@requires_database
def test_no_se_agenda_en_el_pasado_ni_con_quien_no_existe(
    agenda: Agenda, make_user: UserFactory
) -> None:
    client = agenda.client
    past = datetime.now(PANAMA).replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
    response = client.post(f"{API}/appointments", json=agenda.body(past), headers=agenda.reception)
    assert response.status_code == 422 and error_code(response) == "appointment_in_past"
    start = at(agenda.day, 9)
    missing = client.post(
        f"{API}/appointments",
        json=agenda.body(start, patient_id=str(uuid4())),
        headers=agenda.reception,
    )
    assert missing.status_code == 404 and error_code(missing) == "patient_not_found"
    receptionist = run_sql("SELECT id FROM users WHERE email = 'recepcion@example.com'")[0][0]
    not_dentist = client.post(
        f"{API}/appointments",
        json=agenda.body(start, dentist_id=str(receptionist)),
        headers=agenda.reception,
    )
    assert not_dentist.status_code == 404 and error_code(not_dentist) == "dentist_not_found"
    assert client.get(f"{API}/appointments/{uuid4()}", headers=agenda.reception).status_code == 404


# --- editar, cambiar de estado y reprogramar ---


@requires_database
def test_editar_textos_no_toca_el_recordatorio(agenda: Agenda) -> None:
    appointment = agenda.book(at(agenda.day, 9))
    url = f"{API}/appointments/{appointment['id']}"
    edited = agenda.client.patch(
        url,
        json={"observations": "Trae radiografía", "reasons": ["Dolor dental"]},
        headers=agenda.reception,
    )
    assert edited.status_code == 200
    assert edited.json()["observations"] == "Trae radiografía"
    assert [row[0] for row in outbox(appointment["id"])] == ["pending"]
    assert audit("appointment_updated")[0][1] == {"fields": ["observations", "reasons"]}
    # Sin cambios no hay auditoría nueva.
    agenda.client.patch(url, json={"observations": "Trae radiografía"}, headers=agenda.reception)
    assert len(audit("appointment_updated")) == 1
    empty = agenda.client.patch(url, json={"starts_at": None}, headers=agenda.reception)
    assert empty.status_code == 422 and error_code(empty) == "required_field"


@requires_database
def test_mover_la_hora_rehace_el_recordatorio_y_revisa_el_solape(agenda: Agenda) -> None:
    other = agenda.book(at(agenda.day, 10), patient_id=agenda.new_patient("8-222-333"))
    appointment = agenda.book(at(agenda.day, 9))
    url = f"{API}/appointments/{appointment['id']}"
    clash = agenda.client.patch(
        url,
        json={"starts_at": iso(at(agenda.day, 10)), "ends_at": iso(at(agenda.day, 10, 30))},
        headers=agenda.reception,
    )
    assert clash.status_code == 409 and error_code(clash) == "dentist_busy"
    new_start = at(agenda.day + timedelta(days=1), 15)
    moved = agenda.client.patch(
        url,
        json={"starts_at": iso(new_start), "ends_at": iso(new_start + timedelta(minutes=30))},
        headers=agenda.reception,
    )
    assert moved.status_code == 200, moved.text
    rows = outbox(appointment["id"])
    assert [row[0] for row in rows] == ["cancelled", "pending"]
    assert rows[1][1] == new_start - timedelta(hours=24)
    assert [row[0] for row in outbox(other["id"])] == ["pending"]


@requires_database
def test_transiciones_de_estado(agenda: Agenda) -> None:
    client = agenda.client
    appointment = agenda.book(at(agenda.day, 9), status="pendiente")
    url = f"{API}/appointments/{appointment['id']}/status"
    early = client.post(url, json={"status": "atendida"}, headers=agenda.reception)
    assert early.status_code == 409 and error_code(early) == "invalid_transition"
    confirmed = client.post(url, json={"status": "confirmada"}, headers=agenda.reception)
    assert confirmed.json()["status"] == "confirmada"
    not_started = client.post(url, json={"status": "atendida"}, headers=agenda.reception)
    assert not_started.status_code == 409 and error_code(not_started) == "appointment_not_started"
    # La cita ya pasó (se mueve en la base para simular el paso del tiempo).
    run_sql(
        "UPDATE appointments SET starts_at = now() - interval '1 hour', "
        "ends_at = now() - interval '30 minutes' WHERE id = :id",
        id=appointment["id"],
    )
    attended = client.post(url, json={"status": "atendida"}, headers=agenda.reception)
    assert attended.status_code == 200 and attended.json()["status"] == "atendida"
    assert [row[0] for row in outbox(appointment["id"])] == ["cancelled"]
    closed = client.post(url, json={"status": "cancelada", "reason": "x"}, headers=agenda.reception)
    assert closed.status_code == 409
    edit = client.patch(
        f"{API}/appointments/{appointment['id']}",
        json={"observations": "x"},
        headers=agenda.reception,
    )
    assert edit.status_code == 409 and error_code(edit) == "appointment_closed"
    assert [row[1] for row in audit("appointment_status_changed")] == [
        {"from": "pendiente", "to": "confirmada"},
        {"from": "confirmada", "to": "atendida"},
    ]


@requires_database
def test_cancelar_pide_motivo_y_libera_el_horario(agenda: Agenda) -> None:
    client = agenda.client
    appointment = agenda.book(at(agenda.day, 9))
    url = f"{API}/appointments/{appointment['id']}/status"
    no_reason = client.post(
        url, json={"status": "cancelada", "reason": " "}, headers=agenda.reception
    )
    assert no_reason.status_code == 422 and error_code(no_reason) == "required_field"
    cancelled = client.post(
        url, json={"status": "cancelada", "reason": "Paciente viaja"}, headers=agenda.reception
    )
    assert cancelled.json()["status"] == "cancelada"
    assert cancelled.json()["cancel_reason"] == "Paciente viaja"
    assert [row[0] for row in outbox(appointment["id"])] == ["cancelled"]
    agenda.book(at(agenda.day, 9))  # el horario quedó libre


@requires_database
def test_reprogramar_enlaza_la_cita_nueva_con_la_original(agenda: Agenda) -> None:
    client = agenda.client
    room = client.post(f"{API}/rooms", json={"name": "Sillón 1"}, headers=agenda.admin).json()
    original = agenda.book(at(agenda.day, 9), room_id=room["id"], description="Control")
    url = f"{API}/appointments/{original['id']}/reschedule"
    # Se puede mover a un horario que se cruza con el de la propia cita original.
    new_start = at(agenda.day, 9, 15)
    body = {
        "starts_at": iso(new_start),
        "ends_at": iso(new_start + timedelta(minutes=30)),
        "reason": "Llega tarde",
    }
    response = client.post(url, json=body, headers=agenda.reception)
    assert response.status_code == 201, response.text
    new = response.json()
    assert new["id"] != original["id"]
    assert new["rescheduled_from_id"] == original["id"]
    assert new["reschedule_reason"] == "Llega tarde"
    assert new["room"] == {"id": room["id"], "name": "Sillón 1"}
    assert new["description"] == "Control"
    old = client.get(f"{API}/appointments/{original['id']}", headers=agenda.reception).json()
    assert old["status"] == "reprogramada"
    assert [row[0] for row in outbox(original["id"])] == ["cancelled"]
    assert [row[0] for row in outbox(new["id"])] == ["pending"]
    assert audit("appointment_rescheduled") == [(original["id"], {"new_appointment_id": new["id"]})]
    again = client.post(url, json=body, headers=agenda.reception)
    assert again.status_code == 409 and error_code(again) == "appointment_closed"
    # Al reprogramar otra vez se puede quitar el consultorio con room_id: null.
    second = client.post(
        f"{API}/appointments/{new['id']}/reschedule",
        json=body
        | {
            "starts_at": iso(at(agenda.day, 11)),
            "ends_at": iso(at(agenda.day, 11, 30)),
            "room_id": None,
        },
        headers=agenda.reception,
    )
    assert second.status_code == 201 and second.json()["room"] is None
    missing_reason = client.post(
        f"{API}/appointments/{second.json()['id']}/reschedule",
        json={"starts_at": body["starts_at"], "ends_at": body["ends_at"]},
        headers=agenda.reception,
    )
    assert missing_reason.status_code == 422


# --- consultar la agenda ---


@requires_database
def test_listar_por_rango_odontologo_paciente_y_estado(
    agenda: Agenda, make_user: UserFactory
) -> None:
    client = agenda.client
    other_dentist = agenda.new_dentist(make_user, "otro@example.com")
    other_patient = agenda.new_patient("8-222-333")
    a = agenda.book(at(agenda.day, 9))
    b = agenda.book(at(agenda.day, 10), dentist_id=other_dentist, patient_id=other_patient)
    c = agenda.book(at(agenda.day + timedelta(days=1), 9))
    client.post(
        f"{API}/appointments/{c['id']}/status",
        json={"status": "cancelada", "reason": "x"},
        headers=agenda.reception,
    )
    week = {"from": iso(at(agenda.day, 0)), "to": iso(at(agenda.day + timedelta(days=7), 0))}

    def ids(**params: Any) -> list[str]:
        response = client.get(f"{API}/appointments", params=week | params, headers=agenda.reception)
        assert response.status_code == 200, response.text
        return [item["id"] for item in response.json()]

    assert ids() == [a["id"], b["id"], c["id"]]
    assert ids(dentist_id=other_dentist) == [b["id"]]
    assert ids(patient_id=agenda.patient_id) == [a["id"], c["id"]]
    assert ids(status=["cancelada"]) == [c["id"]]
    assert ids(status=["confirmada", "pendiente"]) == [a["id"], b["id"]]
    one_day = {"from": iso(at(agenda.day, 9, 15)), "to": iso(at(agenda.day, 10))}
    response = client.get(f"{API}/appointments", params=one_day, headers=agenda.reception)
    assert [item["id"] for item in response.json()] == [a["id"]]
    too_long = client.get(
        f"{API}/appointments",
        params={"from": iso(at(agenda.day, 0)), "to": iso(at(agenda.day + timedelta(days=90), 0))},
        headers=agenda.reception,
    )
    assert too_long.status_code == 422 and error_code(too_long) == "invalid_period"
    backwards = client.get(
        f"{API}/appointments",
        params={"from": week["to"], "to": week["from"]},
        headers=agenda.reception,
    )
    assert backwards.status_code == 422


def test_si_el_choque_entre_transacciones_persiste_se_pide_reintentar() -> None:
    from app.modules.agenda.application.use_cases import AgendaDeps, CreateAppointment
    from app.shared.domain import RetryableConflict

    calls = 0

    async def always_conflict() -> Any:
        nonlocal calls
        calls += 1
        raise RetryableConflict

    use_case = CreateAppointment(AgendaDeps(*([None] * 8)))  # type: ignore[arg-type]
    with pytest.raises(DomainError) as error:
        asyncio.run(use_case._retrying(always_conflict))
    assert error.value.code == "concurrent_conflict"
    assert calls == 3


@requires_database
def test_un_bloqueo_mutuo_real_en_la_base_se_convierte_en_reintento(
    agenda: Agenda, make_user: UserFactory
) -> None:
    """Dos transacciones que se esperan una a la otra: Postgres aborta una (40P01) y el
    repositorio la entrega como ``RetryableConflict``, que el caso de uso repite."""
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.modules.agenda.infrastructure.repositories import SqlAppointmentRepository

    other_dentist = make_user("otro@example.com", roles=(Role.ODONTOLOGO,)).id
    dentist = UUID(agenda.dentist_id)
    patients = [UUID(agenda.patient_id)] + [
        UUID(agenda.new_patient(f"8-900-{index}")) for index in range(1, 4)
    ]
    start = at(agenda.day, 10)

    def appointment(patient: UUID, dentist_id: UUID) -> Appointment:
        return Appointment(
            patient_id=patient,
            dentist_id=dentist_id,
            starts_at=start,
            ends_at=start + timedelta(minutes=30),
            created_by=None,
        )

    assert TEST_DATABASE_URL is not None
    database_url = TEST_DATABASE_URL

    async def race() -> list[Any]:
        engine = create_engine(database_url)
        factory = create_session_factory(engine)
        both_first = asyncio.Barrier(2)

        async def side(session: AsyncSession, first: Appointment, second: Appointment) -> str:
            repository = SqlAppointmentRepository(session)
            await repository.add(first)
            await both_first.wait()
            # Cada una choca con la cita que la otra aún no confirma: se esperan entre sí.
            await repository.add(second)
            await session.commit()
            return "confirmada"

        async def one(first: Appointment, second: Appointment) -> Any:
            async with factory() as session:
                return await side(session, first, second)

        try:
            return list(
                await asyncio.gather(
                    one(appointment(patients[0], dentist), appointment(patients[2], other_dentist)),
                    one(appointment(patients[1], other_dentist), appointment(patients[3], dentist)),
                    return_exceptions=True,
                )
            )
        finally:
            await engine.dispose()

    results = asyncio.run(race())
    assert sorted(type(result).__name__ for result in results) == ["RetryableConflict", "str"], (
        results
    )
    # La que perdió se deshizo entera; la otra guardó sus dos citas.
    assert run_sql("SELECT count(*) FROM appointments") == [(2,)]


@requires_database
def test_otros_errores_de_la_base_no_se_disfrazan(agenda: Agenda) -> None:
    """Un error que no es un choque de horario conocido sale tal cual: no se confunde con
    un ``dentist_busy`` ni con un reintento."""
    from sqlalchemy.exc import DBAPIError, IntegrityError

    from app.modules.agenda.infrastructure.repositories import SqlAppointmentRepository
    from app.shared.domain import RetryableConflict

    start = at(agenda.day, 10)

    assert TEST_DATABASE_URL is not None
    database_url = TEST_DATABASE_URL

    async def add(appointment: Appointment) -> None:
        engine = create_engine(database_url)
        try:
            async with create_session_factory(engine)() as session:
                await SqlAppointmentRepository(session).add(appointment)
        finally:
            await engine.dispose()

    def appointment(**overrides: Any) -> Appointment:
        values: dict[str, Any] = {
            "patient_id": UUID(agenda.patient_id),
            "dentist_id": UUID(agenda.dentist_id),
            "starts_at": start,
            "ends_at": start + timedelta(minutes=30),
            "created_by": None,
        }
        values.update(overrides)
        return Appointment(**values)

    # Un paciente que no existe viola una clave foránea que no está en la tabla de choques.
    with pytest.raises(IntegrityError, match="fk_appointments_patient_id_patients|foreign key"):
        asyncio.run(add(appointment(patient_id=uuid4())))
    # Un texto más largo que la columna es un error de datos, no un bloqueo mutuo.
    with pytest.raises(DBAPIError) as error:
        asyncio.run(add(appointment(treatment_type="x" * 121)))
    assert not isinstance(error.value, IntegrityError)
    assert not isinstance(error.value, RetryableConflict)
    assert run_sql("SELECT count(*) FROM appointments") == [(0,)]
