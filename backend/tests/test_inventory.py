"""S8: inventario de insumos. Las existencias salen de sumar los movimientos."""

import asyncio
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import DBAPIError

from app.modules.identity.domain.entities import Role
from app.modules.inventory.application.use_cases import MovementInput
from app.modules.inventory.composition import Inventory
from app.modules.inventory.domain.entities import (
    Item,
    ItemCategory,
    MovementKind,
    StockFilter,
    StockState,
    matches_stock,
    summarize,
)
from app.shared.db import create_engine, create_session_factory
from app.shared.domain import DomainError, RequestContext
from tests.conftest import (
    TEST_DATABASE_URL,
    UserFactory,
    bearer,
    login,
    requires_database,
    run_sql,
)

API = "/api/v1/inventory"
PANAMA = timezone(timedelta(hours=-5))
TODAY = date(2026, 12, 12)


def error_code(response: Any) -> str:
    code: str = response.json()["error"]["code"]
    return code


def item(**overrides: Any) -> Item:
    values: dict[str, Any] = {
        "sku": "MAT-001",
        "name": "Guantes",
        "category": ItemCategory.BIOSEGURIDAD,
        "unit": "caja",
        "minimum": Decimal("5"),
        "created_by": uuid4(),
        "created_at": datetime.now(UTC),
        "unit_cost": Decimal("8.50"),
        "quantity": Decimal("10"),
    }
    values.update(overrides)
    return Item(**values)


# ---------------------------------------------------------------- unidades


def test_estado_de_existencias_y_vencimiento() -> None:
    assert item().stock_state is StockState.DISPONIBLE
    assert item(quantity=Decimal("5")).stock_state is StockState.BAJO
    assert item(quantity=Decimal("0")).stock_state is StockState.AGOTADO
    assert item().value == Decimal("85.00")
    assert item(quantity=Decimal("-1")).value == Decimal("0.00")

    expired = item(expiration_date=TODAY - timedelta(days=1))
    soon = item(expiration_date=TODAY + timedelta(days=90))
    later = item(expiration_date=TODAY + timedelta(days=91))
    assert expired.expired(TODAY) and not expired.expiring_soon(TODAY)
    assert soon.expiring_soon(TODAY) and not soon.expired(TODAY)
    assert not later.expiring_soon(TODAY) and not item().expiring_soon(TODAY)

    low = item(quantity=Decimal("2"))
    assert matches_stock(low, StockFilter.BAJO, TODAY)
    assert not matches_stock(low, StockFilter.DISPONIBLE, TODAY)
    assert not matches_stock(low, StockFilter.AGOTADO, TODAY)
    assert matches_stock(soon, StockFilter.VENCIMIENTO, TODAY)
    assert matches_stock(low, StockFilter.TODOS, TODAY)

    summary = summarize([item(), low, expired, soon, item(archived_at=datetime.now(UTC))], TODAY)
    assert (summary.active_items, summary.low_stock, summary.expired) == (4, 1, 1)
    assert summary.expiring_soon == 1
    assert summary.total_value == Decimal("272.00")


# ---------------------------------------------------------------- API


@dataclass
class Bodega:
    client: TestClient
    admin: dict[str, str]
    reception: dict[str, str]
    dentist: dict[str, str]

    def create(self, **body: Any) -> dict[str, Any]:
        data = {"sku": "MAT-001", "name": "Guantes de nitrilo", "category": "bioseguridad"}
        data.update(body)
        response = self.client.post(f"{API}/items", json=data, headers=self.reception)
        assert response.status_code == 201, response.text
        result: dict[str, Any] = response.json()
        return result

    def move(self, item_id: str, kind: str, quantity: str, **extra: Any) -> Any:
        return self.client.post(
            f"{API}/items/{item_id}/movements",
            json={"kind": kind, "quantity": quantity, **extra},
            headers=self.dentist,
        )


@pytest.fixture
def bodega(client: TestClient, make_user: UserFactory) -> Bodega:
    make_user()
    make_user("recepcion@example.com", roles=(Role.RECEPCION,))
    make_user("doctora@example.com", roles=(Role.ODONTOLOGO,))
    return Bodega(
        client=client,
        admin=bearer(login(client)),
        reception=bearer(login(client, "recepcion@example.com")),
        dentist=bearer(login(client, "doctora@example.com")),
    )


@requires_database
def test_alta_y_movimientos_calculan_las_existencias(bodega: Bodega) -> None:
    created = bodega.create(
        unit="caja",
        minimum="6",
        unit_cost="8.50",
        initial_quantity="18",
        supplier="Dental Supply Panamá",
        lot="GN-2408",
        expiration_date="2027-08-31",
    )
    item_id = created["id"]
    assert created["quantity"] == "18.00" and created["stock_state"] == "disponible"
    assert created["value"] == "153.00"

    entrada = bodega.move(item_id, "entrada", "2", reference="Factura 991")
    assert entrada.status_code == 201, entrada.text
    assert entrada.json()["item"]["quantity"] == "20.00"
    salida = bodega.move(item_id, "salida", "14.5")
    assert salida.json()["movement"]["delta"] == "-14.50"
    assert salida.json()["item"]["stock_state"] == "bajo"
    ajuste = bodega.move(item_id, "ajuste", "4")  # conteo físico: hay 4, no 5.5
    assert ajuste.json()["movement"]["delta"] == "-1.50"
    assert ajuste.json()["movement"]["quantity"] == "1.50"

    detail = bodega.client.get(f"{API}/items/{item_id}", headers=bodega.dentist).json()
    assert detail["quantity"] == "4.00"
    assert run_sql("SELECT sum(delta) FROM inventory_movements") == [(Decimal("4.00"),)]

    too_much = bodega.move(item_id, "salida", "4.01")
    assert too_much.status_code == 409 and error_code(too_much) == "insufficient_stock"
    for kind, quantity in (("inicial", "1"), ("entrada", "0"), ("ajuste", "4")):
        response = bodega.move(item_id, kind, quantity)
        assert response.status_code == 422 and error_code(response) == "invalid_movement"
    tomorrow = (datetime.now(PANAMA).date() + timedelta(days=1)).isoformat()
    future = bodega.move(item_id, "entrada", "1", occurred_on=tomorrow)
    assert future.status_code == 422
    assert bodega.move(item_id, "salida", "-1").status_code == 422
    assert bodega.move(str(uuid4()), "entrada", "1").status_code == 404

    movements = bodega.client.get(
        f"{API}/movements?item_id={item_id}", headers=bodega.reception
    ).json()
    assert [m["kind"] for m in movements] == ["ajuste", "salida", "entrada", "inicial"]
    assert movements[0]["item_name"] == "Guantes de nitrilo"
    only_in = bodega.client.get(f"{API}/movements?kind=entrada", headers=bodega.reception)
    assert [m["reference"] for m in only_in.json()] == ["Factura 991"]
    today = datetime.now(PANAMA).date().isoformat()
    assert (
        len(
            bodega.client.get(
                f"{API}/movements?from={today}&to={today}&limit=2", headers=bodega.reception
            ).json()
        )
        == 2
    )
    missing = bodega.client.get(f"{API}/movements?item_id={uuid4()}", headers=bodega.reception)
    assert missing.status_code == 404
    yesterday = (datetime.now(PANAMA).date() - timedelta(days=1)).isoformat()
    reversed_period = bodega.client.get(
        f"{API}/movements?from={today}&to={yesterday}", headers=bodega.reception
    )
    assert reversed_period.status_code == 422
    assert error_code(reversed_period) == "invalid_period"

    audit = run_sql(
        "SELECT action, details FROM audit_log WHERE entity_type = 'inventory_item' "
        "ORDER BY occurred_at"
    )
    assert audit[0] == ("inventory_item_created", {})
    assert [a for a, _ in audit[1:]] == ["inventory_movement_recorded"] * 3
    assert audit[1][1]["kind"] == "entrada"


@requires_database
def test_codigo_unico_edicion_y_retiro(bodega: Bodega) -> None:
    client = bodega.client
    first = bodega.create()
    repeated = client.post(
        f"{API}/items",
        json={"sku": "mat-001", "name": "Otro", "category": "otro"},
        headers=bodega.reception,
    )
    assert repeated.status_code == 409 and error_code(repeated) == "sku_taken"
    with_space = client.post(
        f"{API}/items",
        json={"sku": "MAT 9", "name": "Otro", "category": "otro"},
        headers=bodega.reception,
    )
    assert with_space.status_code == 422

    patched = client.patch(
        f"{API}/items/{first['id']}",
        json={"name": "Guantes talla M", "minimum": "3", "lot": "", "location": "Estante 1"},
        headers=bodega.reception,
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["name"] == "Guantes talla M" and patched.json()["lot"] is None
    assert patched.json()["location"] == "Estante 1"
    same = client.patch(
        f"{API}/items/{first['id']}", json={"name": "Guantes talla M"}, headers=bodega.reception
    )
    assert same.status_code == 200
    empty = client.patch(f"{API}/items/{first['id']}", json={"name": None}, headers=bodega.admin)
    assert empty.status_code == 422 and error_code(empty) == "required_field"
    second = bodega.create(sku="MAT-002", name="Mascarillas")
    clash = client.patch(
        f"{API}/items/{second['id']}", json={"sku": "MAT-001"}, headers=bodega.reception
    )
    assert clash.status_code == 409 and error_code(clash) == "sku_taken"
    assert client.patch(f"{API}/items/{uuid4()}", json={}, headers=bodega.admin).status_code == 404
    updated = run_sql("SELECT details FROM audit_log WHERE action = 'inventory_item_updated'")
    assert updated == [({"fields": ["location", "minimum", "name"]},)]

    assert (
        client.post(f"{API}/items/{first['id']}/archive", headers=bodega.reception).status_code
        == 403
    )
    archived = client.post(f"{API}/items/{first['id']}/archive", headers=bodega.admin)
    assert archived.status_code == 200 and archived.json()["archived"] is True
    again = client.post(f"{API}/items/{first['id']}/archive", headers=bodega.admin)
    assert again.status_code == 409 and error_code(again) == "inventory_item_archived"
    gone = client.post(f"{API}/items/{uuid4()}/archive", headers=bodega.admin)
    assert gone.status_code == 404
    assert bodega.move(first["id"], "entrada", "1").status_code == 409
    edit = client.patch(f"{API}/items/{first['id']}", json={"name": "X"}, headers=bodega.admin)
    assert edit.status_code == 409
    # El código del producto retirado queda libre.
    assert bodega.create(sku="MAT-001", name="Guantes nuevos")["sku"] == "MAT-001"
    listed = client.get(f"{API}/items?include_archived=true", headers=bodega.dentist).json()
    assert len(listed) == 3


@requires_database
def test_busqueda_filtros_y_resumen(bodega: Bodega) -> None:
    today = datetime.now(PANAMA).date()
    bodega.create(
        sku="ANE-1",
        name="Anestesia lidocaína 2%",
        category="medicamentos",
        minimum="5",
        unit_cost="24",
        initial_quantity="3",
        expiration_date=(today + timedelta(days=20)).isoformat(),
    )
    bodega.create(
        sku="ALG-1",
        name="Algodón en rollo",
        category="material_odontologico",
        minimum="5",
        unit_cost="4.50",
    )
    bodega.create(
        sku="ESP-5",
        name="Espejo bucal #5",
        category="instrumental",
        minimum="5",
        unit_cost="3.80",
        initial_quantity="15",
    )
    bodega.create(
        sku="RES-A2",
        name="Resina A2",
        category="material_odontologico",
        minimum="4",
        unit_cost="18.75",
        initial_quantity="12",
        expiration_date=(today - timedelta(days=1)).isoformat(),
    )

    def names(query: str) -> list[str]:
        response = bodega.client.get(f"{API}/items?{query}", headers=bodega.dentist)
        assert response.status_code == 200, response.text
        return [i["name"] for i in response.json()]

    assert names("q=LIDOCAINA") == ["Anestesia lidocaína 2%"]
    assert names("q=algodon rollo") == ["Algodón en rollo"]
    assert names("q=100%") == []
    assert names("q=esp5") == ["Espejo bucal #5"]
    assert names("q=RESA2") == ["Resina A2"]
    assert names("category=material_odontologico") == ["Algodón en rollo", "Resina A2"]
    assert names("stock=bajo") == ["Algodón en rollo", "Anestesia lidocaína 2%"]
    assert names("stock=agotado") == ["Algodón en rollo"]
    assert names("stock=disponible") == ["Espejo bucal #5", "Resina A2"]
    assert names("stock=vencimiento") == ["Anestesia lidocaína 2%", "Resina A2"]

    summary = bodega.client.get(f"{API}/summary", headers=bodega.reception).json()
    assert summary == {
        "active_items": 4,
        "low_stock": 1,
        "out_of_stock": 1,
        "expired": 1,
        "expiring_soon": 1,
        "total_value": "354.00",  # 3×24 + 15×3.80 + 12×18.75
    }


@requires_database
def test_permisos_del_inventario(bodega: Bodega, make_user: UserFactory) -> None:
    client = bodega.client
    body = {"sku": "X-1", "name": "Producto", "category": "otro"}
    assert client.post(f"{API}/items", json=body, headers=bodega.dentist).status_code == 403
    assert client.get(f"{API}/items", headers=bodega.dentist).status_code == 200
    make_user("soporte@example.com", roles=(Role.SOPORTE,))
    support = bearer(login(client, "soporte@example.com"))
    assert client.get(f"{API}/items", headers=support).status_code == 403
    assert client.get(f"{API}/summary").status_code == 401


@requires_database
def test_los_movimientos_no_se_editan_ni_borran(bodega: Bodega) -> None:
    bodega.create(initial_quantity="5")
    with pytest.raises(DBAPIError, match="no se modifican"):
        run_sql("UPDATE inventory_movements SET delta = 50")
    with pytest.raises(DBAPIError, match="no se modifican"):
        run_sql("DELETE FROM inventory_movements")


@requires_database
def test_salidas_simultaneas_no_dejan_existencias_negativas(bodega: Bodega) -> None:
    """Diez salidas de 1 a la vez sobre 5 en existencia: salen cinco, nunca menos de 0."""
    created = bodega.create(initial_quantity="5")
    item_id = UUID(created["id"])
    actor = run_sql("SELECT id FROM users WHERE email = 'doctora@example.com'")[0][0]
    assert TEST_DATABASE_URL is not None

    async def run() -> list[Any]:
        engine = create_engine(TEST_DATABASE_URL)
        factory = create_session_factory(engine)

        async def attempt() -> Any:
            async with factory() as session:
                inventory = Inventory(session, "America/Panama")
                data = MovementInput(kind=MovementKind.SALIDA, quantity=Decimal("1"))
                return await inventory.move().execute(actor, item_id, data, RequestContext())

        try:
            return list(
                await asyncio.gather(*(attempt() for _ in range(10)), return_exceptions=True)
            )
        finally:
            await engine.dispose()

    results = asyncio.run(run())
    failures = [r for r in results if isinstance(r, BaseException)]
    assert len(failures) == 5
    assert all(isinstance(f, DomainError) and f.code == "insufficient_stock" for f in failures)
    assert run_sql(
        "SELECT sum(delta) FROM inventory_movements WHERE item_id = :id", id=item_id
    ) == [(Decimal("0.00"),)]
